#!/usr/bin/env python3
"""Idempotent, no-outreach sync of curated Oil & Gas Connect data into Atlas.

Reads curated local source files only. Does NOT turn search snippets into people.
Requires a scoped `oilandgas_connect` MongoDB write user in MONGODB_URI.
No API keys printed. No outgoing email, calendar, or invitation functions.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
from datetime import datetime, timezone

ROOT=Path(__file__).resolve().parents[1]
DB="oilandgas_connect"

def load(path, key):
    return json.loads((ROOT/path).read_text("utf-8"))[key]

def docs():
    companies=load("connect-data/companies.json","companies")
    leads=load("connect-data/operator-ic-review-queue.json","leads")
    contacts=load("connect-data/professionals.json","professionals")
    routes=load("connect-data/contact-routes.json","records")
    sources=load("connect-data/email-discovery-sources.json","sources")
    candidates=load("connect-data/operator-person-candidates.json","candidates")
    data={
      "companies":[{"_id":x["id"],**{k:v for k,v in x.items() if k!="id"}} for x in companies],
      "professionals":[
        *[{"_id":x["id"],"record_type":"operator_discovery_lead",**{k:v for k,v in x.items() if k not in ("id","email","email_discovery")}} for x in leads],
        *[{"_id":x["id"],"record_type":"published_business_contact",**{k:v for k,v in x.items() if k not in ("id","email")}} for x in contacts]
      ],
      "contacts":[
        *[{"_id":"email-"+x["id"],"professional_id":x["id"],"company":x["company"],"email":x["email"],
          "source_url":x.get("source_url"),"status":"published_unconfirmed","contact_eligible":False}
          for x in contacts if x.get("email")],
        *[{"_id":"route-"+x["id"],"record_type":"department_route",**{k:v for k,v in x.items() if k!="id"}} for x in routes]
      ],
      "discovery_sources":[{"_id":x["id"],**{k:v for k,v in x.items() if k!="id"}} for x in sources],
      "professional_candidates":[{"_id":x["id"],**{k:v for k,v in x.items() if k!="id"}} for x in candidates],
    }
    # Structured candidates remain in a separate review collection and are NOT published as contacts.
    # Manual contact evidence from leads is not merged without a dedicated review.
    return data

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--dry-run",action="store_true")
    args=parser.parse_args()
    data=docs()
    counts={k:len(v) for k,v in data.items()}
    print("Staged record counts (no contact details):", json.dumps(counts,sort_keys=True))
    if args.dry_run:
        print("DRY RUN ONLY. No database changes.")
        return
    uri=os.getenv("MONGODB_URI","").strip()
    if not uri:
        print("MONGODB_URI not configured; skipping sync without modifying Atlas.")
        return
    from pymongo import MongoClient, UpdateOne
    with MongoClient(uri,serverSelectionTimeoutMS=8000,appname="OilGasConnectSync") as client:
        db=client[DB]
        # Guard against accidental writes into any other database.
        if db.name!=DB:
            raise RuntimeError("Wrong database")
        for collection,records in data.items():
            ops=[UpdateOne({"_id":x["_id"]},{"$set":{k:v for k,v in x.items() if k!="_id"}},upsert=True) for x in records]
            if ops:
                result=db[collection].bulk_write(ops,ordered=False)
                print(collection,"matched",result.matched_count,"upserted",result.upserted_count,"modified",result.modified_count)
        db["discovery_history"].insert_one({
            "event":"curated_source_sync","at":datetime.now(timezone.utc),
            "record_counts":counts,"outreach_enabled":False
        })
    print("Sync complete. No messages or invitations sent.")

if __name__=="__main__":
    main()
