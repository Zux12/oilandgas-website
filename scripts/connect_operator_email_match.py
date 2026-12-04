#!/usr/bin/env python3
"""Operator I&C email evidence matcher — no outreach, no public email exports.

Matches complete, explicitly published BUSINESS emails to named engineers on
permitted operator webpages. Uses strict company+name+role matching from either
Schema.org Person objects or self-contained staff cards. No guessing, SMTP,
mailbox probing, automated LinkedIn access or email delivery. A private MongoDB
connection is required to persist newly discovered addresses. Otherwise only a
public email-free status report is committed.

Operator pages are taken from the robots-respecting crawler's trusted index;
official contact pages in the curated source list are also eligible. Download
is limited, same-domain, and honours robots policies on each URL.
"""
from __future__ import annotations
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

from connect_api_free_discovery import normalized_url, same_domain, robots_allowed
from connect_operator_extraction import (
    StructuredPerson, StaffCards, walk, is_person, normalized,
    TECHNICAL, ROLE, LABEL_NAME, LABEL_ROLE, LABEL_ORG
)

ROOT=Path(__file__).resolve().parents[1]
LEADS=ROOT/"connect-data/operator-ic-review-queue.json"
CANDIDATES=ROOT/"connect-data/operator-person-candidates.json"
PAGES=ROOT/"connect-data/api-free-discovery.json"
COMPANIES=ROOT/"connect-data/companies.json"
REPORT=ROOT/"connect-data/operator-email-evidence.json"
CONTACT_EMAIL=re.compile(r"(?<![\w.+-])([A-Z0-9._%+-]{1,64}@[A-Z0-9.-]+\.[A-Z]{2,18})(?![\w.-])",re.I)
KNOWN_GENERIC={"info","support","help","contact","sales","recruitment","careers","admin","procurement","general","enquiries","inquiries","service","customerservice","noreply","no-reply","hr"}
MAX_PAGES=4

def email_ok(address):
    if not isinstance(address,str):return False
    value=address.strip().lower()
    if not CONTACT_EMAIL.fullmatch(value):return False
    local=value.split("@",1)[0]
    if local in KNOWN_GENERIC or local.startswith(("noreply","no-reply","support","sales")):return False
    return True

def email_sources_for_person(person):
    raw=person.get("email")
    if isinstance(raw,str):
        raw=raw.removeprefix("mailto:")
        return [raw] if email_ok(raw) else []
    return []

def named_contacts_html(body,company):
    """Extract only within an explicit Name/Role/Company/Email card."""
    parser=StructuredPerson();parser.feed(body)
    contacts=[]
    for block in parser.blocks:
        for item in walk(block):
            if not is_person(item):continue
            role=str(item.get("jobTitle") or "").strip()
            if role and (not TECHNICAL.search(role) or not ROLE.search(role)):continue
            works=item.get("worksFor")
            affiliates=item.get("affiliation")
            orgs=[]
            for value in (works,affiliates):
                if isinstance(value,str):orgs.append(value)
                elif isinstance(value,dict):orgs.append(value.get("name",""))
                elif isinstance(value,list):
                    orgs.extend(v.get("name","") if isinstance(v,dict) else str(v) for v in value)
            if normalized(company) not in [normalized(v) for v in orgs]:continue
            name=str(item.get("name") or "").strip()
            if len(name.split())<2:continue
            for addr in email_sources_for_person(item):
                contacts.append({"name":name,"role":role,"email":addr,"type":"structured"})
    # Unstructured contact cards: no proximity-based inference across different
    # people. Require name, role, company and exactly one complete email inside
    # the SAME article/li/tr card.
    p=StaffCards();p.feed(body)
    for block in p.blocks:
        name=LABEL_NAME.search(block)
        role=LABEL_ROLE.search(block)
        employer=LABEL_ORG.search(block)
        if not (name and employer):continue
        if normalized(employer.group(1))!=normalized(company):continue
        job=role.group(1).strip() if role else ''
        if job and (not TECHNICAL.search(job) or not ROLE.search(job)):continue
        emails=sorted({m.group(1).lower() for m in CONTACT_EMAIL.finditer(block) if email_ok(m.group(1))})
        # Ambiguous staff card with multiple addresses is never assigned.
        if len(emails)!=1:continue
        contacts.append({"name":name.group(1).strip(),"role":job,"email":emails[0],"type":"staff_card"})
    return contacts

def match_named_contacts(contacts,people,company):
    """Require exact normalized name AND company. No approximate identity linking."""
    byname={}
    for p in people:
        if normalized(p.get("company"))==normalized(company):
            byname.setdefault(normalized(p.get("name")),[]).append(p)
    accepted=[]
    for row in contacts:
        matches=byname.get(normalized(row["name"]),[])
        if len(matches)!=1:continue
        p=matches[0]
        technical_role=str(p.get('role') or '')
        if not TECHNICAL.search(technical_role) or not ROLE.search(technical_role):continue
        if not email_ok(row["email"]):continue
        accepted.append({"professional_id":p.get("id"),"company":company,
                        "name":row["name"],"email":row["email"],
                        "role":row["role"],"evidence_type":row["type"]})
    return accepted

def eligible_pages():
    operators={x["name"]:x for x in json.loads(COMPANIES.read_text("utf-8"))["companies"] if x.get("category")=="Operator"}
    pages=json.loads(PAGES.read_text("utf-8")).get("results",[])
    valid=[]
    for row in pages:
        company=row.get("searched_company")
        if company not in operators:continue
        url=normalized_url(row.get("url",""))
        official=normalized_url(operators[company].get("website",""))
        if url and official and same_domain(urlsplit(url).hostname,urlsplit(official).hostname):
            valid.append((company,url))
    # Rotation through all indexed pages, but do not spam same page every run.
    valid=sorted(set(valid))
    slot=int(datetime.now(timezone.utc).timestamp()//300)
    begin=(slot*MAX_PAGES)%max(1,len(valid))
    return [valid[(begin+i)%len(valid)] for i in range(min(MAX_PAGES,len(valid)))]

def download(url):
    # Reuse same-domain redirect and content protections of API-free crawler.
    from connect_operator_extraction import fetch_raw
    return fetch_raw(url)

def persist_privately(items):
    uri=os.getenv("OILGAS_CONNECT_MONGODB_URI","").strip()
    if not uri or not items:return "not_configured"
    from pymongo import MongoClient,UpdateOne
    # URI should be supplied from a scoped write-only secret.
    with MongoClient(uri,serverSelectionTimeoutMS=7000,appname="ConnectEmailEvidence") as client:
        db=client["oilandgas_connect"]
        ops=[]
        for x in items:
            key=hashlib.sha256((x["professional_id"]+"|"+x["email"].lower()).encode()).hexdigest()[:32]
            ops.append(UpdateOne({"_id":"found-"+key},{"$set":{
              "professional_id":x["professional_id"],"company":x["company"],
              "email":x["email"],"source_url":x["source_url"],
              "evidence_type":x["evidence_type"],
              "status":"published_source_needs_review","contact_eligible":False,
              "last_seen_at":datetime.now(timezone.utc)
            }},upsert=True))
        db["contacts"].bulk_write(ops,ordered=False)
    return "stored_in_private_db"

def run():
    now=datetime.now(timezone.utc).isoformat(timespec="seconds")
    people=json.loads(LEADS.read_text("utf-8"))["leads"]+json.loads(CANDIDATES.read_text("utf-8")).get("candidates",[])
    checked=[];all_matches=[];seen=set()
    for company,url in eligible_pages():
        row={"company":company,"url":url}
        if not robots_allowed(url):
            row["status"]="robots_unavailable_or_disallowed";checked.append(row);continue
        try:
            html=download(url)
            matched=match_named_contacts(named_contacts_html(html,company),people,company)
            for item in matched:
                item["source_url"]=url
                key=(item["professional_id"],item["email"])
                if key not in seen:
                    all_matches.append(item);seen.add(key)
            row.update(status="scanned",matching_people=len(matched))
        except Exception as e:
            row.update(status="unavailable",error=type(e).__name__)
        checked.append(row)
    private_status="not_configured"
    if all_matches:
        private_status=persist_privately(all_matches)
    # Never persist email or name/email pairs in publicly committed reports.
    report={
      "schema_version":1,"updated_at":now,"outreach_enabled":False,
      "pages_attempted":len(checked),"pages":checked,
      "source_backed_email_matches_this_run":len(all_matches),
      "private_storage_status":private_status,
      "notice":"Only full named business email matches from same-source company pages; no guessed addresses, no public email values, no email or calendar delivery."
    }
    previous={}
    if REPORT.exists():
        try:previous=json.loads(REPORT.read_text("utf-8"))
        except (ValueError,OSError):pass
    if {k:v for k,v in previous.items() if k!="updated_at"} != {k:v for k,v in report.items() if k!="updated_at"}:
        REPORT.write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n","utf-8")
    print(f"Operator email matching: pages={len(checked)}, matches={len(all_matches)}, storage={private_status}, outreach=disabled")
    return report

if __name__=="__main__":
    run()
