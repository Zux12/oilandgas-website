#!/usr/bin/env python3
"""Search-index discovery for Oil & Gas Connect.

Uses an opt-in Brave Search API key on the server side. Does not scrape LinkedIn
or search engine pages, infer emails, or send any communications. Search hits
are *evidence candidates*, NOT verified people or contactable engineers.
No full personal email addresses are written to the public repository.
"""
from __future__ import annotations
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
COMPANIES = ROOT / "connect-data/companies.json"
OUTPUT = ROOT / "connect-data/web-discovery-index.json"
MAX_RESULTS = 450
MAX_QUERIES_PER_DAY = 36
MAX_RESULTS_PER_QUERY = 10
# Conservative metadata filtering: search snippets are untrusted.
EMAIL_RE = re.compile(r"(?<![\w.+-])[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.I)
PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d[\d\s.()\-]{9,}\d)(?!\d)")
HTML_RE = re.compile(r"<[^>]+>")
TOPICS = [
    ("Metering", '"custody transfer" OR "flow metering" engineer'),
    ("Instrumentation", '"instrument and control" engineer'),
    ("Analysers", '"process analyser" OR "process analyzer" engineer'),
    ("Automation", '"DCS" OR "SIS" instrumentation engineer'),
]
# Target operator companies; the text should not be interpreted as verified employment.
FOCUS = [
    "PETRONAS", "PETRONAS Carigali", "PETRONAS Gas", "ExxonMobil",
    "Shell", "PRefChem", "PTTEP", "Pertamina", "ADNOC", "Saudi Aramco",
    "Chevron", "TotalEnergies", "BP", "ConocoPhillips"
]

def clean_text(text, limit):
    text = HTML_RE.sub(" ", str(text or ""))
    text = EMAIL_RE.sub("[email omitted]", text)
    text = PHONE_RE.sub("[phone omitted]", text)
    return re.sub(r"\s+", " ", text).strip()[:limit]

def canonical_url(url):
    try:
        p = urlsplit(str(url))
        if p.scheme != "https" or not p.hostname or p.username or p.password:
            return ""
        if p.hostname.lower() in {"localhost", "127.0.0.1"}:
            return ""
        # Drop tracking queries, fragments and userinfo. Only metadata URL is stored.
        return urlunsplit(("https", p.hostname.lower(), p.path or "/", "", ""))
    except ValueError:
        return ""

def load_existing():
    if OUTPUT.exists():
        try:
            return json.loads(OUTPUT.read_text("utf-8"))
        except (OSError, ValueError):
            pass
    return {}

def query_index(utc_now):
    # One rotating company/topic combination per scheduled run.
    slot = int(utc_now.timestamp() // 300)
    return slot % (len(FOCUS)*len(TOPICS))

def search_brave(q, key):
    endpoint = "https://api.search.brave.com/res/v1/web/search?" + urlencode({
        "q":q, "count":MAX_RESULTS_PER_QUERY, "search_lang":"en", "country":"ALL"
    })
    req = Request(endpoint, headers={
        "X-Subscription-Token": key,
        "Accept": "application/json",
        "User-Agent": "OilGasConnectDiscovery/0.3"
    })
    with urlopen(req, timeout=22) as resp:
        return json.load(resp).get("web",{}).get("results",[])

def main():
    now=datetime.now(timezone.utc)
    timestamp=now.isoformat(timespec="seconds")
    old=load_existing()
    index={x["id"]:x for x in old.get("results",[]) if isinstance(x,dict) and x.get("id")}
    state={
        "schema_version":1,
        "updated_at":old.get("updated_at"),
        "provider":"Brave Search API",
        "provider_status":"not_configured",
        "run_status":"idle",
        "notice":"Web search results are unverified leads only. No emails saved, sent, inferred, or published.",
        "queries_today":old.get("queries_today",0),
        "query_day":old.get("query_day"),
        "last_query":old.get("last_query"),
        "last_search_at":old.get("last_search_at"),
        "results":list(index.values())
    }
    key=os.environ.get("BRAVE_SEARCH_API_KEY","").strip()
    if not key:
        state["run_status"]="missing_api_key"
        state["provider_status"]="requires_api_key"
    else:
        state["provider_status"]="configured"
        day=now.strftime("%Y-%m-%d")
        if state["query_day"]!=day:
            state["query_day"]=day
            state["queries_today"]=0
        # Budget max 36 calls per day. The 5-min workflow can still check local sources.
        if state["queries_today"] >= MAX_QUERIES_PER_DAY:
            state["run_status"]="daily_budget_reached"
        else:
            index_no=query_index(now)
            company=FOCUS[index_no // len(TOPICS)]
            topic,keywords=TOPICS[index_no % len(TOPICS)]
            q=f'"{company}" {keywords} oil gas'
            try:
                results=search_brave(q,key)
                for result in results:
                    url=canonical_url(result.get("url"))
                    title=clean_text(result.get("title"),180)
                    description=clean_text(result.get("description"),360)
                    if not url or not title:
                        continue
                    # URL+query-target provenance, never claim the person works for the target.
                    rid=hashlib.sha256(url.encode()).hexdigest()[:20]
                    prior=index.get(rid, {})
                    index[rid]={
                        "id":rid, "url":url, "title":title,
                        "description":description, "searched_company":company,
                        "searched_topic":topic, "found_at":prior.get("found_at",timestamp),
                        "last_seen_at":timestamp, "review_status":"unverified_search_result"
                    }
                state["queries_today"]+=1
                state["last_query"]=q
                state["last_search_at"]=timestamp
                state["run_status"]="success"
            except (HTTPError, URLError, TimeoutError, ValueError, OSError) as exc:
                state["run_status"]="search_error_"+type(exc).__name__
    state["results"]=sorted(index.values(),key=lambda x:(x.get("last_seen_at",""),x["id"]), reverse=True)[:MAX_RESULTS]
    state["result_count"]=len(state["results"])
    comparable={k:v for k,v in state.items() if k!="updated_at"}
    previous_comparable={k:v for k,v in old.items() if k!="updated_at"}
    if comparable!=previous_comparable:
        state["updated_at"]=timestamp
        OUTPUT.write_text(json.dumps(state,indent=2,ensure_ascii=False)+"\n","utf-8")
    print(f"Provider={state['provider_status']} run={state['run_status']} evidence={state['result_count']}")
    return 0  # Missing key should not fail unrelated email-source checks.

if __name__=="__main__":
    sys.exit(main())
