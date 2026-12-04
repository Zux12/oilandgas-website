#!/usr/bin/env python3
"""Read public technical-presentation PDFs for explicitly attributed work emails.
No outreach. Public GitHub report includes counts only, never email values.
Potential matches are retained only in a scoped private MongoDB when enabled.
"""
from __future__ import annotations
import io,json,os,re,sys
from datetime import datetime,timezone
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.parse import urlsplit
from urllib.error import HTTPError,URLError
from urllib.robotparser import RobotFileParser
from pypdf import PdfReader

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/"connect-data/operator-email-documents.json"
REPORT=ROOT/"connect-data/operator-document-email-report.json"
AGENT="OilGasConnectResearchBot"
PATTERN=re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,18}",re.I)

def clean(s):
    return re.sub(r"\s+"," ",str(s or "")).strip().lower()

def named_emails(text,person):
    # Only the exact named paragraph/slide. Avoid crossing into another person's entry.
    text=clean(text)
    name=clean(person["name"])
    role=clean(person["role"])
    pos=text.find(name)
    if pos<0:return []
    # Restrict to adjacent paragraph content. Stop before another email/name.
    before=text[max(0,pos-180):pos]
    after=text[pos+len(name):pos+len(name)+360]
    if role not in (before+" "+after):
        return []
    found=PATTERN.findall(after)
    # Do not assign another person's address from a following block.
    if len(set(found))!=1:return []
    return found

def inspect_pdf(data,people):
    reader=PdfReader(io.BytesIO(data),strict=False)
    matches=[]
    for page_index,page in enumerate(reader.pages[:70]):
        text=page.extract_text() or ""
        if not text:continue
        for person in people:
            emails=named_emails(text,person)
            if len(emails)==1:
                matches.append({"id":person["id"],"name":person["name"],
                    "email":emails[0].lower(),"page":page_index+1})
    # Require a single consistent email for each person.
    clean_matches=[]
    for person in people:
        m=[x for x in matches if x["id"]==person["id"]]
        emails={x["email"] for x in m}
        if len(emails)==1:clean_matches.append(m[0])
    return clean_matches

def download(url):
    parsed=urlsplit(url)
    if parsed.scheme!="https" or parsed.hostname not in {"cdn.osisoft.com"}:
        raise ValueError("Source host not allowlisted")
    robots=RobotFileParser()
    robots.set_url("https://"+parsed.hostname+"/robots.txt")
    try:robots.read()
    except (HTTPError,URLError,TimeoutError,OSError):raise ValueError("robots unavailable")
    if not robots.can_fetch(AGENT,url):raise ValueError("robots disallowed")
    with urlopen(Request(url,headers={"User-Agent":AGENT}),timeout=18) as response:
        if "pdf" not in response.headers.get("Content-Type","").lower():
            raise ValueError("source not PDF")
        data=response.read(12_000_001)
        if len(data)>12_000_000:raise ValueError("PDF too large")
        return data

def store_private(matches,source):
    uri=os.getenv("OILGAS_CONNECT_MONGODB_URI","").strip()
    if not uri or not matches:return "not_configured"
    from pymongo import MongoClient,UpdateOne
    with MongoClient(uri,serverSelectionTimeoutMS=7000) as client:
        db=client["oilandgas_connect"]
        ops=[]
        for item in matches:
            ops.append(UpdateOne({"_id":"email-"+item["id"]},{"$set":{
                "professional_id":item["id"],"company":source["operator"],
                "email":item["email"],"source_url":source["url"],
                "source_published_year":source["year"],"page":item["page"],
                "status":"published_historical_unconfirmed","contact_eligible":False
            }},upsert=True))
        db["contacts"].bulk_write(ops,ordered=False)
    return "stored"

def main():
    prior={}
    if REPORT.is_file():
        try:prior=json.loads(REPORT.read_text("utf-8"))
        except ValueError:pass
    last=prior.get("checked_at")
    if last:
        try:
            if (datetime.now(timezone.utc)-datetime.fromisoformat(last)).total_seconds()<21600:
                print("PDF evidence refresh not due.")
                return 0
        except ValueError:pass
    src=json.loads(SOURCE.read_text("utf-8"))["sources"]
    items=[]
    for source in src:
        record={"source_id":source["id"],"operator":source["operator"],"source_year":source["year"]}
        try:
            matches=inspect_pdf(download(source["url"]),source["people"])
            record["status"]="scanned"
            record["complete_name_email_matches"]=len(matches)
            record["storage"]=store_private(matches,source)
        except Exception as error:
            record["status"]="unavailable"
            record["reason"]=type(error).__name__
            record["complete_name_email_matches"]=0
            record["storage"]="not_attempted"
        items.append(record)
    report={"schema_version":1,"checked_at":datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "source_count":len(items),"matched_count":sum(x["complete_name_email_matches"] for x in items),
            "sources":items,
            "notice":"Historical published work email evidence. Current delivery unconfirmed. No addresses in public report. No outreach."}
    if {k:v for k,v in prior.items() if k!="checked_at"}!={k:v for k,v in report.items() if k!="checked_at"}:
        REPORT.write_text(json.dumps(report,indent=2)+"\n","utf-8")
    print("Archived operator PDFs:",len(items),"name/email matches",report["matched_count"],"no messages sent.")
    return 0

if __name__=="__main__":sys.exit(main())
