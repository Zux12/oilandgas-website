#!/usr/bin/env python3
"""Oil & Gas Connect source-aware profile enrichment. Python stdlib only.
Public OpenAlex, known publicly linked profiles; no LinkedIn scraping or password access.
Run from repository root: python3 scripts/connect_enrich.py
"""
import datetime as dt
import json
import os
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DIR=ROOT/"connect-data"
MANIFEST=DIR/"contact-directory-manifest.json"
OUTPUT=DIR/"contact-enrichment.json"
STATUS=DIR/"enrichment-progress.json"
CHUNK=int(os.getenv("ENRICH_RESEARCH_BATCH","35"))
UA="OilGasConnect-Enrichment/1.0 (public scholarly metadata; non-commercial source citation)"
TODAY=dt.datetime.now(dt.timezone.utc).date().isoformat()

def read(path, default=None):
    try:
        return json.loads((ROOT/path).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError) as e:
        print("Could not read",path,str(e),file=sys.stderr)
        return default

def write(path,obj):
    target=ROOT/path
    target.parent.mkdir(parents=True,exist_ok=True)
    tmp=target.with_suffix(target.suffix+".tmp")
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    tmp.replace(target)

def norm(s):
    return re.sub(r"\s+"," ",unicodedata.normalize("NFKD",str(s or "")).lower().strip())

def namekey(s):
    return re.sub(r"[^a-z0-9 ]","",norm(s))

def valid_email(s):
    return re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-zA-Z]{2,}",str(s or "").strip()) is not None

def fetch_json(url):
    try:
        req=urllib.request.Request(url,headers={"User-Agent":UA,"Accept":"application/json"})
        with urllib.request.urlopen(req,timeout=14) as resp:
            if resp.status!=200:return {}
            return json.load(resp)
    except Exception as e:
        print("Research source unavailable:",str(e)[:160],file=sys.stderr)
        return {}

def find_indexed_linkedin(name, org):
    """Search only public search-engine listings; never access LinkedIn directly."""
    if len(namekey(name).split()) < 2:return None
    # Require both full-name tokens and a matching organisation in public search summary.
    query='site:linkedin.com/in/ "'+name+'" "'+org+'"'
    url="https://www.bing.com/search?format=rss&q="+urllib.parse.quote(query)
    try:
        req=urllib.request.Request(url,headers={"User-Agent":UA,"Accept":"application/rss+xml"})
        with urllib.request.urlopen(req,timeout=9) as resp:
            root=ET.fromstring(resp.read(250000))
        for item in root.findall(".//item"):
            title=(item.findtext("title") or "").strip()
            description=(item.findtext("description") or "").strip()
            link=(item.findtext("link") or "").strip()
            host=urllib.parse.urlparse(link).hostname or ""
            if not (host=="linkedin.com" or host.endswith(".linkedin.com")):continue
            if not urllib.parse.urlparse(link).path.startswith("/in/"):continue
            tokens=[x for x in namekey(name).split() if len(x)>2]
            if len(tokens)<2 or not all(t in namekey(title) for t in tokens):continue
            if org_family(org) not in norm(title+" "+description):continue
            return link.split("?")[0]
    except Exception as e:
        print("Indexed LinkedIn search unavailable:",str(e)[:100],file=sys.stderr)
    return None

def organization_name(rec):
    return str(rec.get("company") or rec.get("organization") or "").strip()

def org_family(text):
    s=norm(text)
    if any(k in s for k in ["petronas","mrcsb","ppmsb","gts/pd&t","pcfssb","pgb"]):
        return "petronas"
    if "emerson" in s:return "emerson"
    if "yokogawa" in s:return "yokogawa"
    return re.sub(r"[^a-z0-9]","",s)

def prioritize(rec):
    s=norm(" ".join([rec.get("company",""),rec.get("role",""),rec.get("discipline",""),rec.get("classification","")]))
    if "mrcsb" in s or "ppmsb" in s:return 0
    if "petronas" in s or "gts" in s:return 1
    if any(k in s for k in ["emerson","honeywell","yokogawa","abb","endress"]):return 2
    return 3

def run():
    manifest=read("connect-data/contact-directory-manifest.json",{})
    files=manifest.get("email_source_files",[])
    merged={}
    sources=0
    for path in files:
        data=read(path,{})
        for person in data.get("records",data.get("contacts",[])):
            email=norm(person.get("email"))
            if not valid_email(email):continue
            sources+=1
            p=merged.setdefault(email,{"email":email})
            for k in ["name","company","role","discipline","classification","source_year","source_url"]:
                v=person.get(k)
                if not v or norm(v) in ["not recorded","not independently verified","organisation not recorded","historical source contact","needs role verification"]:
                    continue
                if not p.get(k) or (k=="company" and org_family(p.get(k))=="petronas" and "MRCSB" in str(v)):
                    p[k]=v
    # Record-reconciliation is source derived; do not invent actual job titles.
    old=read("connect-data/contact-enrichment.json",{})
    enriched=old.get("profiles",{}) if isinstance(old.get("profiles"),dict) else {}
    verified=read("connect-data/verified-role-evidence-2026-12-09.json",{})
    verified_profiles=verified.get("profiles",{}) if isinstance(verified.get("profiles"),dict) else {}
    progress=read("connect-data/enrichment-progress.json",{})
    for email,p in merged.items():
        e=enriched.setdefault(email,{})
        if not e.get("historical_department") and p.get("role"):
            e["historical_department"]=p["role"]
            e["historical_department_source"]="existing_collected_directory"
        if not e.get("historical_organisation") and p.get("company"):
            e["historical_organisation"]=p["company"]
        u=p.get("source_url")
        if u and "linkedin.com/in/" in str(u).lower() and not e.get("linkedin_url"):
            e["linkedin_url"]=u
            e["linkedin_evidence"]="Previously published profile link; current title not reconfirmed"
        if "name" in p and not e.get("name"):e["name"]=p["name"]
        if "company" in p and not e.get("company"):e["company"]=p["company"]
        e.setdefault("verification_status","historical_unverified")
    # Preserve human-reviewed, externally sourced role evidence across recurring runs.
    for email,evidence in verified_profiles.items():
        if email not in enriched:continue
        e=enriched[email]
        for key in ["verified_role","verified_discipline","verified_role_source",
                    "verified_role_source_date","role_verification_status","classification"]:
            if evidence.get(key):e[key]=evidence[key]
    # Research unverified roles first within the priority operator/vendor groups.
    def rank(p):
        email=norm(p.get("email"))
        verified_role=bool(verified_profiles.get(email,{}).get("verified_role"))
        needs=norm(p.get("classification"))=="needs role verification"
        return (prioritize(p), verified_role, not needs, email)
    candidates=sorted((p for p in merged.values() if len(namekey(p.get("name","")).split())>=2),key=rank)
    cursor=int(progress.get("cursor",0))
    searched=0
    accepted=0
    investigated=[]
    for offset in range(min(CHUNK,len(candidates))):
        idx=(cursor+offset)%len(candidates)
        p=candidates[idx];email=p["email"];entry=enriched[email]
        investigated.append(email)
        searched+=1
        name=str(p.get("name",""))
        q=urllib.parse.urlencode({"search":name,"per-page":6})
        data=fetch_json("https://api.openalex.org/authors?"+q)
        matches=[]
        for author in data.get("results",[]):
            if namekey(author.get("display_name"))!=namekey(name):continue
            institutions=author.get("last_known_institutions") or []
            aff=" ".join(i.get("display_name","") for i in institutions)
            if org_family(p.get("company")) not in ["petronas","emerson","yokogawa"]:
                # For unknown organisations, prefer not to assert a personal identity.
                continue
            if org_family(p.get("company")) not in norm(aff):
                continue
            matches.append(author)
        if len(matches)==1:
            a=matches[0]
            entry["scholarly_profile_url"]=a.get("id")
            entry["scholarly_source"]="OpenAlex author metadata"
            entry["scholarly_match_basis"]="Exact normalized full name + matching listed institution (not current employment verification)"
            entry["scholarly_checked_at"]=TODAY
            if a.get("orcid"):entry["orcid_url"]=a["orcid"]
            entry["scholarly_works_count"]=a.get("works_count",0)
            accepted+=1
        # A public search result is a *candidate*, not proof of current employment.
        # LinkedIn's website is not crawled; no password or private data is used.
        if offset < 8 and not entry.get("linkedin_url") and not entry.get("linkedin_candidate_url"):
            org=p.get("company") or ""
            if org and name:
                candidate=find_indexed_linkedin(name,org)
                if candidate:
                    entry["linkedin_candidate_url"]=candidate
                    entry["linkedin_candidate_status"]="Public search-index candidate; identity and current role unverified"
                    entry["linkedin_candidate_source"]="Bing RSS public index"
        entry["last_researched_at"]=TODAY
        if offset%8==7:time.sleep(1)
    nextcursor=(cursor+searched)%len(candidates) if candidates else 0
    # Keep the overlay to published source emails only (no private-account merging).
    enriched={k:v for k,v in enriched.items() if k in merged}
    complete=sum(bool(x.get("historical_department")) and bool(x.get("historical_organisation")) for x in enriched.values())
    scholarly=sum(bool(x.get("scholarly_profile_url")) for x in enriched.values())
    verified_roles=sum(bool(x.get("verified_role")) for x in enriched.values())
    linkedin=sum(bool(x.get("linkedin_url")) for x in enriched.values())
    linkedin_candidates=sum(bool(x.get("linkedin_candidate_url")) for x in enriched.values())
    write("connect-data/contact-enrichment.json",{"schema_version":1,"updated_at":TODAY,"profiles":enriched})
    write("connect-data/enrichment-progress.json",{
        "schema_version":1,"updated_at":TODAY,"total_records":len(merged),
        "source_rows_read":sources,"historical_org_and_department":complete,
        "public_scholarly_matches":scholarly,"externally_sourced_role_records":verified_roles,"previously_needs_role_verification_resolved":verified.get("previously_needs_role_verification_resolved",0),"existing_linkedin_links":linkedin,"indexed_linkedin_candidates":linkedin_candidates,
        "research_attempted_this_run":searched,"new_scholarly_matches_this_run":accepted,
        "cursor":nextcursor,"priority_order":"MRCSB/PPMSB; PETRONAS/GTS; vendors; others",
        "research_source":"OpenAlex; existing supplied public LinkedIn profile URLs",
        "linkedin_policy":"No LinkedIn login, automated scraping or inferred current positions",
        "verification_note":"Historical departments from existing correspondence are not current job titles."
    })
    print(json.dumps({"total":len(merged),"internal_completed":complete,"scholarly":scholarly,"researched":searched,"new_matches":accepted,"cursor":nextcursor}))

if __name__=="__main__":run()
