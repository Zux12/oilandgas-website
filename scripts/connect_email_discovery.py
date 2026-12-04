#!/usr/bin/env python3
"""Oil & Gas Connect: consent-aware, no-outreach professional email discovery.

Reads known operator I&C leads; searches ONLY explicitly approved public company
contact pages listed in connect-data/email-discovery-sources.json.
Extracts already published person/email pairs from those pages. Does not crawl
LinkedIn, SignalHire, mail domains, login pages, or search engines; never
generates addresses or calls mail/calendar APIs.

Outputs a summary report and saves only complete explicitly published
professional business emails, source-linked to named operator leads, into the
public GitHub operator contact directory. No outreach.
"""
from __future__ import annotations

import argparse
import html
from html.parser import HTMLParser
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse, urljoin
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

ROOT = Path(__file__).resolve().parents[1]
SOURCE_LIST = ROOT / "connect-data/email-discovery-sources.json"
LEADS = ROOT / "connect-data/operator-ic-review-queue.json"
REPORT = ROOT / "connect-data/email-discovery-report.json"
MAX_BYTES = 450_000
EMAIL = re.compile(r"(?<![\w.+-])([A-Z0-9._%+-]{1,64}@[A-Z0-9.-]+\.[A-Z]{2,16})(?![\w.-])", re.I)

class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.parts = []
    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "svg", "noscript"}:
            self.skip += 1
        elif tag in {"p", "li", "tr", "td", "th", "br", "div", "section", "article", "h1", "h2", "h3"}:
            self.parts.append("\n")
        if tag == "a":
            for k, v in attrs:
                if k == "href" and v and v.startswith("mailto:"):
                    self.parts.append(" " + v[7:].split("?")[0] + " ")
    def handle_endtag(self, tag):
        if tag in {"script", "style", "svg", "noscript"} and self.skip:
            self.skip -= 1
        elif tag in {"p", "li", "tr", "td", "th", "div", "section", "article"}:
            self.parts.append("\n")
    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)
    def text(self):
        return html.unescape("".join(self.parts))

def normalize_name(name):
    name = re.sub(r"\b(ir|ts|dr|prof|ceng|pe|peng|p eng)\b\.?","", name.lower())
    return " ".join(re.findall(r"[a-z]+",name))

def allowed_url(url, domains):
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        return False
    host = parsed.hostname.lower()
    return any(host == d or host.endswith("." + d) for d in domains)

def read_page(url, domains):
    if not allowed_url(url, domains):
        raise ValueError("URL not in approved public company domains")
    # No redirect following: prevents cross-domain fetch and login-page hops.
    class NoRedirect(__import__("urllib.request", fromlist=["HTTPRedirectHandler"]).HTTPRedirectHandler):
        def redirect_request(self, request, fp, code, msg, headers, newurl):
            return None
    opener = __import__("urllib.request", fromlist=["build_opener"]).build_opener(NoRedirect())
    req = Request(url, headers={"User-Agent":"OilGasConnectContactSourceChecker/0.1 (public company directory metadata)", "Accept":"text/html"})
    with opener.open(req, timeout=15) as resp:
        ctype = resp.headers.get("Content-Type","").lower()
        if "text/html" not in ctype:
            raise ValueError("Only plain public HTML supported")
        raw = resp.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Source exceeds size cap")
        parser = VisibleText()
        parser.feed(raw.decode("utf-8", errors="replace"))
        return parser.text()

def find_pairs(text, leads, company):
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    # Require full individual name near the address, not a shared company inbox.
    results=[]
    for p in leads:
        if p.get("company","").casefold()!=company.casefold():
            continue
        normalized=normalize_name(p["name"])
        if len(normalized)<7:
            continue
        tokens=normalized.split()
        if len(tokens)<2:
            continue
        for i,line in enumerate(lines):
            near=" ".join(lines[max(0,i-1):min(len(lines),i+3)])
            if not all(re.search(r"\b"+re.escape(t)+r"\b",near.lower()) for t in tokens):
                continue
            found=[m.group(1) for m in EMAIL.finditer(near)]
            # Name+email proximity may be ambiguous if several addresses appear.
            if len(set(found))==1:
                results.append((p["id"], found[0]))
                break
    return results

def run(offline=False):
    sources=json.loads(SOURCE_LIST.read_text("utf-8"))
    leads=json.loads(LEADS.read_text("utf-8"))["leads"]
    now=datetime.now(timezone.utc).isoformat(timespec="seconds")
    checked=[]; candidates={}; public_matches=[]
    all_sources=[x for x in sources.get("sources",[]) if x.get("enabled") and x.get("kind")=="company_named_contact_page"]
    batch_size=4
    slot=int(datetime.now(timezone.utc).timestamp()//300)
    start=(slot % max(1,(len(all_sources)+batch_size-1)//batch_size))*batch_size
    for source in all_sources[start:start+batch_size]:
        if not source.get("enabled") or source.get("kind")!="company_named_contact_page":
            continue
        url=source["url"]; company=source["company"]
        domains=[x.strip().lower() for x in source.get("approved_domains",[]) if x.strip()]
        record={"source_id":source["id"],"company":company,"url":url}
        try:
            if offline:
                fixture=ROOT / "tests/fixtures" / (source["id"] + ".html")
                if not fixture.is_file():
                    record["status"]="fixture_missing";checked.append(record);continue
                parser=VisibleText();parser.feed(fixture.read_text("utf-8"));body=parser.text()
            else:
                body=read_page(url,domains)
            matches=find_pairs(body,leads,company)
            from connect_operator_email_match import email_ok
            for lead_id,email in matches:
                candidates.setdefault(lead_id,[]).append({"email":email,"source_id":source["id"]})
                if email_ok(email):
                    lead=next((p for p in leads if p.get("id")==lead_id),None)
                    if lead:
                        public_matches.append({
                            "professional_id":lead_id,
                            "company":lead.get("company",company),
                            "name":lead.get("name",""),
                            "role":lead.get("role",""),
                            "email":email,
                            "source_url":url,
                            "evidence_type":"curated_operator_contact_page"
                        })
            record["status"]="scanned";record["matched_professionals"]=len(matches)
        except (HTTPError, URLError, ValueError, TimeoutError, OSError) as exc:
            record["status"]="unavailable";record["reason"]=type(exc).__name__
        checked.append(record)
    # Never publish conflicts: when multiple emails appear for one person,
    # retain the review count but do not assume any one address is correct.
    from connect_operator_email_match import persist_published_business_emails
    lead_map={p["id"]:p for p in leads}
    ambiguous={lead_id for lead_id,items in candidates.items()
               if len({v["email"].casefold() for v in items})>1}
    publishable=[x for x in public_matches if x["professional_id"] not in ambiguous]
    github_new,github_total=persist_published_business_emails(publishable,leads)
    # Report displays counts and source metadata, not address values.
    statuses=[]
    for p in leads:
        entries=candidates.get(p["id"],[])
        emails={x["email"].casefold() for x in entries}
        status="found_in_public_source_pending_private_import" if len(emails)==1 else "ambiguous" if len(emails)>1 else "no_source_match"
        statuses.append({"professional_id":p["id"],"status":status,"source_ids":sorted(set(x["source_id"] for x in entries))})
    report={"schema_version":1,"updated_at":now,"no_outreach":True,
       "notice":"Public metadata only. No personal email addresses stored in this report, no messages sent.",
       "sources_checked":checked,"lead_statuses":statuses,
       "new_published_work_emails_saved":github_new,
       "total_operator_work_emails_in_github":github_total,
       "found_count":sum(x["status"]=="found_in_public_source_pending_private_import" for x in statuses)}
    REPORT.write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n","utf-8")
    print(f"Checked {len(checked)} approved sources. Candidates {report['found_count']}. Published work email matches saved to GitHub directory.")
    return report

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--offline-fixtures",action="store_true")
    args=parser.parse_args()
    run(offline=args.offline_fixtures)
