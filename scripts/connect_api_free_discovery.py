#!/usr/bin/env python3
"""API-free, no-outreach, operator-first I&C web page discovery.

Crawls only publicly accessible, robots-allowed HTML at curated organisation
domains, following a small number of relevant internal links each run.
Results are *candidate page evidence*, not verified people or email contacts.
Never scrapes LinkedIn, bypasses access controls, guesses emails, or sends mail.
No extracted emails or personal phone numbers are persisted in public files.
"""
from __future__ import annotations
import hashlib
from html import unescape
from html.parser import HTMLParser
import json
import re
import socket
import sys
import time
from datetime import datetime, timezone
from ipaddress import ip_address
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit, urlunsplit, unquote
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.robotparser import RobotFileParser

ROOT = Path(__file__).resolve().parents[1]
COMPANY_FILE = ROOT / "connect-data/companies.json"
OUTPUT = ROOT / "connect-data/api-free-discovery.json"
AGENT = "OilGasConnectResearchBot"
MAX_PER_RUN = 4
MAX_BYTES = 240_000
MAX_QUEUE = 350
MAX_RECORDS = 400
MAX_LINKS_PER_PAGE = 6
MAX_PER_HOST = 1
STOP_DOMAINS = ("linkedin.com", "signalhire.com", "rocketreach.co", "zoominfo.com",
                "facebook.com", "instagram.com", "x.com", "twitter.com")
RELEVANCE = re.compile(
    r"instrument(?:ation)?|meter(?:ing)?|custody transfer|analy[sz]er|"
    r"process automation|control systems?|scada|dcs|plc|safety instrumented|"
    r"maintenance|engineering|technical authorit|fiscal measurement", re.I)
NAVIGATION = re.compile(r"contact|people|team|leadership|engineering|technical|"
                        r"instrument|meter|analy[sz]|automation|"
                        r"our-business|operations|expertise|career|media|news", re.I)
EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", re.I)
PHONE = re.compile(r"(?<!\d)(?:\+?\d[\d\s.()\-]{10,}\d)(?!\d)")
WHITESPACE = re.compile(r"\s+")

class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ignore = 0
        self.texts = []
        self.links = []
        self.in_title = False
        self.title = []
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("script", "style", "svg", "noscript", "iframe"):
            self.ignore += 1
        if tag == "title":
            self.in_title = True
        if tag == "a" and not self.ignore:
            href = attrs.get("href", "")
            if href: self.links.append(href)
        if tag in ("h1", "h2", "h3", "p", "li", "br", "div"):
            self.texts.append("\n")
    def handle_endtag(self, tag):
        if tag in ("script", "style", "svg", "noscript", "iframe") and self.ignore:
            self.ignore -= 1
        if tag == "title": self.in_title = False
    def handle_data(self, data):
        if self.ignore: return
        if self.in_title: self.title.append(data)
        self.texts.append(data)

def sanitize(s, limit=400):
    s = WHITESPACE.sub(" ", unescape(re.sub(r"<[^>]+>", " ", str(s or "")))).strip()
    s = EMAIL.sub("[contact omitted]", s)
    s = PHONE.sub("[number omitted]", s)
    return s[:limit]

def hostname_ok(host):
    if not host or host == "localhost" or host.endswith(".local") or host.endswith(".internal"):
        return False
    if host in STOP_DOMAINS or any(host.endswith("." + d) for d in STOP_DOMAINS):
        return False
    try:
        ip_address(host)
        return False
    except ValueError:
        return "." in host

def normalized_url(raw):
    try:
        p = urlsplit(raw)
        host = (p.hostname or "").lower()
        if p.scheme != "https" or not hostname_ok(host) or p.username or p.password or p.port not in (None, 443):
            return ""
        if re.search(r"\.(pdf|docx?|xlsx?|pptx?|zip|png|jpg|jpeg|gif|svg|mp4|ics)(?:$|[?#])", p.path, re.I):
            return ""
        return urlunsplit(("https", host, p.path or "/", "", ""))
    except (ValueError, UnicodeError):
        return ""

def same_domain(host, seed_host):
    return host == seed_host or host.endswith("." + seed_host) or seed_host.endswith("." + host)

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None

opener = build_opener(NoRedirect())
class CompanyRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        target=normalized_url(newurl)
        source=urlsplit(request.full_url).hostname or ""
        if not target:
            return None
        new_host=urlsplit(target).hostname or ""
        if not same_domain(new_host,source):
            return None
        # Re-check target robots policies before following a same-company redirect.
        if not robots_allowed(target):
            return None
        return super().redirect_request(request,fp,code,msg,headers,target)
page_opener = build_opener(CompanyRedirect())
robot_cache = {}
def robots_allowed(url):
    host=urlsplit(url).hostname
    if host not in robot_cache:
        robots = RobotFileParser()
        robots.set_url("https://" + host + "/robots.txt")
        try:
            response=opener.open(Request(robots.url, headers={"User-Agent":AGENT}), timeout=8)
            raw=response.read(60_000).decode("utf-8","replace").splitlines()
            robots.parse(raw)
            robot_cache[host]=robots
        except (HTTPError, URLError, TimeoutError, OSError):
            robot_cache[host]=None
    robot=robot_cache[host]
    return robot is not None and robot.can_fetch(AGENT,url)

def fetch(url):
    response=page_opener.open(Request(url,headers={
        "User-Agent":AGENT+" (public industry source indexing)",
        "Accept":"text/html"
    }),timeout=12)
    with response:
        if "text/html" not in response.headers.get("Content-Type","").lower():
            raise ValueError("not_html")
        data=response.read(MAX_BYTES+1)
        if len(data)>MAX_BYTES:
            raise ValueError("oversized_html")
    parser=PageParser()
    parser.feed(data.decode("utf-8","replace"))
    return parser

def main():
    now=datetime.now(timezone.utc).isoformat(timespec="seconds")
    companies=json.loads(COMPANY_FILE.read_text("utf-8"))["companies"]
    # Operators only for this first phase, keeping vendor extension possible.
    operators=[c for c in companies if c.get("category")=="Operator"]
    owners={}
    for c in operators:
        u=normalized_url(c.get("website",""))
        if u:
            host=urlsplit(u).hostname
            owners.setdefault(host,[]).append(c["name"])
    previous={}
    if OUTPUT.exists():
        try: previous=json.loads(OUTPUT.read_text("utf-8"))
        except (OSError,ValueError): previous={}
    results={x["id"]:x for x in previous.get("results",[]) if x.get("id")}
    queue=[x for x in previous.get("queue",[]) if isinstance(x,dict) and x.get("url")]
    known_queue={x["url"] for x in queue}
    for host,names in owners.items():
        seed="https://"+host+"/"
        if seed not in known_queue:
            queue.append({"url":seed,"seed_host":host,"company":names[0],"depth":0,"checked_at":None})
            known_queue.add(seed)
    # Earliest unchecked first. Visited pages rechecked no more than once in 7 days.
    queue.sort(key=lambda x:x.get("checked_at") or "")
    scanned=0;matched=0;blocked=0;errors=0;added=0
    processed_hosts=set()
    for entry in queue:
        if scanned>=MAX_PER_RUN:break
        url=normalized_url(entry["url"])
        seed_host=entry.get("seed_host","")
        if not url or not hostname_ok(seed_host):continue
        host=urlsplit(url).hostname
        if not same_domain(host,seed_host) or host in processed_hosts:continue
        if entry.get("checked_at"):
            try:
                last=datetime.fromisoformat(entry["checked_at"])
                if (datetime.now(timezone.utc)-last).total_seconds()<604800:continue
            except ValueError: pass
        processed_hosts.add(host)
        scanned+=1
        entry["checked_at"]=now
        if not robots_allowed(url):
            blocked+=1
            continue
        try:
            page=fetch(url)
        except (HTTPError,URLError,TimeoutError,ValueError,OSError,UnicodeError):
            errors+=1
            continue
        text=WHITESPACE.sub(" "," ".join(page.texts))
        title=sanitize(" ".join(page.title),150)
        relevant=bool(RELEVANCE.search(title+" "+text[:4000]))
        if relevant:
            rid=hashlib.sha256(url.encode()).hexdigest()[:20]
            old=results.get(rid,{})
            # Snippet contains only short, non-contact page-level context.
            m=RELEVANCE.search(text[:10000])
            start=max(0,m.start()-90) if m else 0
            results[rid]={
                "id":rid,"url":url,"title":title or urlsplit(url).path,
                "description":sanitize(text[start:start+320]),
                "searched_company":entry["company"],
                "searched_topic":"I&C / metering / analysers",
                "found_at":old.get("found_at",now),
                "last_seen_at":now,
                "review_status":"unverified_public_page",
            }
            matched+=1
        if int(entry.get("depth",0))>=2:continue
        links=[]
        for href in page.links:
            joined=normalized_url(urljoin(url,href))
            if not joined or joined in known_queue:continue
            if not same_domain(urlsplit(joined).hostname,seed_host):continue
            if not NAVIGATION.search(unquote(urlsplit(joined).path)):continue
            links.append(joined)
            if len(links)>=MAX_LINKS_PER_PAGE:break
        for link in links:
            queue.append({"url":link,"seed_host":seed_host,"company":entry["company"],
                          "depth":int(entry.get("depth",0))+1,"checked_at":None})
            known_queue.add(link);added+=1
    if len(queue)>MAX_QUEUE:
        unseen=[e for e in queue if not e.get("checked_at")]
        checked=[e for e in queue if e.get("checked_at")]
        queue=(unseen+checked[-max(0,MAX_QUEUE-len(unseen)):])[:MAX_QUEUE]
    result_list=sorted(results.values(), key=lambda x:(x.get("last_seen_at",""),x["id"]),reverse=True)[:MAX_RECORDS]
    state={
        "schema_version":1,
        "provider":"API-free public website crawler",
        "provider_status":"active",
        "run_status":"completed",
        "updated_at":now,
        "notice":"Public company-page evidence only; not verified personnel or contactable emails. No messages sent.",
        "sources_total":len(owners),
        "pages_attempted_this_run":scanned,
        "pages_matched_this_run":matched,
        "robots_or_access_disallowed":blocked,
        "page_errors":errors,
        "new_links_queued":added,
        "queue_size":len(queue),
        "result_count":len(result_list),
        "results":result_list,
        "queue":queue,
    }
    if scanned == 0:
        print("No eligible pages due for checking; preserving previous index.")
        return 0
    # Avoid needless commits if no crawl work (GitHub Actions concurrency).
    before={k:v for k,v in previous.items() if k!="updated_at"}
    after={k:v for k,v in state.items() if k!="updated_at"}
    if before!=after:
        OUTPUT.write_text(json.dumps(state,ensure_ascii=False,indent=2)+"\n","utf-8")
    print(f"API-free check: sources={len(owners)}, pages={scanned}, matches={matched}, blocked={blocked}, errors={errors}, queued={added}")
    return 0

if __name__=="__main__":
    sys.exit(main())
