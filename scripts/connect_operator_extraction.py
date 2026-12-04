#!/usr/bin/env python3
"""Extract source-attributed operator I&C personnel *candidates* from company pages.

Only structured Schema.org Person records with an explicit technical job title
and declared operator affiliation are accepted. No inferred employer, email
guessing, mailto harvesting, third-party lead aggregators or outreach.
Record names/roles with source; hold for review before customer publication.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DISCOVERED = ROOT / "connect-data/api-free-discovery.json"
COMPANIES = ROOT / "connect-data/companies.json"
OUTPUT = ROOT / "connect-data/operator-person-candidates.json"

TECHNICAL = re.compile(
    r"instrument(?:ation)?|meter(?:ing)?|flow measurement|"
    r"analy[sz](?:er|er)|paco|process automation|scada|"
    r"control systems?|process control|dcs|plc|functional safety|"
    r"measurement engineer|technical authorit", re.I
)
ROLE = re.compile(
    r"engineer|specialist|manager|supervisor|technical|"
    r"head|lead|director|technician|authority", re.I
)
SAFE_NAME = re.compile(r"^[^@<>\n\r\d]{5,110}$")

class StructuredPerson(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.reading = False
        self.parts = []
        self.blocks = []
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script" and a.get("type","").lower().split(";")[0].strip()=="application/ld+json":
            self.reading = True
            self.parts = []
    def handle_data(self, data):
        if self.reading:
            self.parts.append(data)
    def handle_endtag(self, tag):
        if tag == "script" and self.reading:
            self.reading = False
            if len("".join(self.parts)) < 180_000:
                try: self.blocks.append(json.loads("".join(self.parts)))
                except (ValueError, TypeError): pass

def walk(value, depth=0):
    if depth>8: return
    if isinstance(value, list):
        for item in value: yield from walk(item, depth+1)
    elif isinstance(value, dict):
        yield value
        for key in ("@graph","mainEntity","itemListElement","author","employee","member","subjectOf"):
            if key in value: yield from walk(value[key], depth+1)

def org_names(org):
    if isinstance(org, str): return [org]
    if isinstance(org, dict): return [str(org.get("name",""))]
    if isinstance(org, list):
        return [name for child in org for name in org_names(child)]
    return []

def is_person(x):
    t = x.get("@type", "")
    t = [t] if isinstance(t,str) else t if isinstance(t,list) else []
    return any(str(v).lower() in ("person","https://schema.org/person") for v in t)

def normalized(name):
    return " ".join(re.findall(r"[a-z0-9]+", str(name).lower()))

def candidates_from_html(body, url, company, aliases):
    parser=StructuredPerson()
    parser.feed(body)
    output=[]
    for block in parser.blocks:
        for person in walk(block):
            if not is_person(person):continue
            name=str(person.get("name","")).strip()
            job=str(person.get("jobTitle","")).strip()
            if not SAFE_NAME.fullmatch(name) or not job or not ROLE.search(job) or not TECHNICAL.search(job):
                continue
            explicit = org_names(person.get("worksFor"))+org_names(person.get("affiliation"))
            if not any(normalized(x) in aliases for x in explicit if normalized(x)):
                continue
            ident = hashlib.sha256((normalized(name)+"|"+normalized(company)).encode()).hexdigest()[:24]
            output.append({
                "id":"operator-schema-"+ident, "name":name, "company":company,
                "role":job[:160], "market":"Not established",
                "discipline":"I&C / metering / analysers",
                "source_url":url, "source_type":"operator_structured_person",
                "review_status":"candidate_not_employment_verified",
                "email_status":"not_collected", "contact_eligible":False
            })
    return output

def main():
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--fixture",help="HTML file for local test")
    parser.add_argument("--url",default="https://example.com/team")
    parser.add_argument("--company",default="Example Operator")
    args=parser.parse_args()
    if args.fixture:
        body=Path(args.fixture).read_text("utf-8")
        hits=candidates_from_html(body,args.url,args.company,{normalized(args.company)})
        print(json.dumps({"candidates":hits},indent=2))
        return 0

    # Only use already crawled, public, relevant company pages.
    from connect_api_free_discovery import robots_allowed, fetch, normalized_url, same_domain
    index=json.loads(DISCOVERED.read_text("utf-8"))
    companies=json.loads(COMPANIES.read_text("utf-8"))["companies"]
    operator_companies={c["name"]:c for c in companies if c.get("category")=="Operator"}
    previous={}
    if OUTPUT.exists():
        try:previous=json.loads(OUTPUT.read_text("utf-8"))
        except (ValueError,OSError):pass
    existing={x["id"]:x for x in previous.get("candidates",[]) if isinstance(x,dict) and x.get("id")}
    now=datetime.now(timezone.utc).isoformat(timespec="seconds")
    pages=sorted(index.get("results",[]),key=lambda x:x.get("last_seen_at",""),reverse=True)
    checks=[];new_count=0
    for page in pages[:5]:
        url=normalized_url(page.get("url",""))
        company=page.get("searched_company")
        if not url or company not in operator_companies:continue
        official_host=__import__("urllib.parse",fromlist=["urlsplit"]).urlsplit(operator_companies[company].get("website","")).hostname or ""
        host=__import__("urllib.parse",fromlist=["urlsplit"]).urlsplit(url).hostname or ""
        if not same_domain(host,official_host) or not robots_allowed(url):continue
        try:
            # The crawler's fetch validates URL, HTML and domain redirect rules.
            # Preserve only schema.org data, never emails from the HTML.
            page_html=fetch_raw(url)
            found=candidates_from_html(page_html,url,company,{normalized(company)})
            checks.append({"url":url,"company":company,"candidate_count":len(found)})
            for p in found:
                if p["id"] not in existing:
                    p["discovered_at"]=now
                    existing[p["id"]]=p
                    new_count+=1
        except Exception as err:
            # Do not expose source HTML or contact info in logs.
            checks.append({"url":url,"company":company,"error":type(err).__name__})
    result={
        "schema_version":1,"updated_at":now,
        "notice":"Source-attributed structured technical personnel candidates only. Not verified employees. No work emails extracted or published; no outreach.",
        "candidate_count":len(existing),
        "new_count":new_count,
        "page_checks":checks,
        "candidates":sorted(existing.values(),key=lambda x:(x["company"],x["name"]))[:300],
    }
    # Only update when useful changes occur, not on idle scheduled runs.
    old_comp={k:v for k,v in previous.items() if k!="updated_at"}
    new_comp={k:v for k,v in result.items() if k!="updated_at"}
    if new_comp!=old_comp:
        OUTPUT.write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n","utf-8")
    print(f"Person extraction reviewed {len(checks)} pages; new={new_count}; total={len(existing)}; no emails sent.")
    return 0

def fetch_raw(url):
    from connect_api_free_discovery import page_opener, Request, MAX_BYTES
    with page_opener.open(Request(url,headers={
        "User-Agent":"OilGasConnectResearchBot (public industry source indexing)",
        "Accept":"text/html"}),timeout=12) as resp:
        if "text/html" not in resp.headers.get("Content-Type","").lower():
            raise ValueError("not_html")
        data=resp.read(MAX_BYTES+1)
        if len(data)>MAX_BYTES:raise ValueError("oversized")
    return data.decode("utf-8","replace")

if __name__=="__main__":
    sys.exit(main())
