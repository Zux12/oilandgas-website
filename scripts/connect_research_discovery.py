#!/usr/bin/env python3
"""Discover public oil-and-gas publication contributors via OpenAlex.

A publication byline is not an employment record, permission to email, or
evidence that an author is currently an engineer or meeting focal point.
No emails are requested or retained. Output is attributed, non-contactable.
"""
from __future__ import annotations
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "connect-data" / "research-discoveries.json"
API = "https://api.openalex.org/works"
TERMS = [
    ("Custody transfer and ultrasonic flow metering", "custody transfer ultrasonic flow meter"),
    ("Oil and gas instrumentation", "oil gas instrumentation control"),
    ("Process and functional safety", "oil gas process safety"),
    ("Asset integrity and reliability", "oil gas asset integrity"),
    ("Refinery automation", "refinery industrial automation"),
]
MAX_WORKS_PER_TOPIC = 12
MAX_AUTHORS_PER_WORK = 12
MAX_CONTRIBUTORS = 100

def get_works(query: str) -> list:
    params = {
        "search": query,
        "filter": "from_publication_date:2021-01-01,type:article",
        "per_page": str(MAX_WORKS_PER_TOPIC),
        "select": "id,title,publication_year,doi,authorships,primary_location",
    }
    key = os.getenv("OPENALEX_API_KEY", "").strip()
    if key:
        params["api_key"] = key
    request = Request(API + "?" + urlencode(params), headers={
        "User-Agent": "OilAndGasConnectResearchDiscovery/0.2 (public scholarly metadata only)",
        "Accept": "application/json",
    })
    with urlopen(request, timeout=25) as response:
        return json.load(response).get("results", [])

def external_http(value: str) -> str:
    if isinstance(value, str) and value.startswith(("https://", "http://")):
        return value
    return ""

def discover() -> tuple[list, list]:
    works, contributors, errors = [], {}, []
    seen_works = set()
    for topic, query in TERMS:
        try:
            result = get_works(query)
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
            errors.append(topic + ": " + type(exc).__name__)
            continue
        for item in result:
            wid = external_http(item.get("id", ""))
            title = (item.get("title") or "").strip()
            if not wid or not title or wid in seen_works:
                continue
            seen_works.add(wid)
            doi = external_http(item.get("doi", ""))
            work = {
                "id": wid, "title": title[:300], "year": item.get("publication_year"),
                "url": doi or wid, "topic": topic,
            }
            works.append(work)
            for a in (item.get("authorships") or [])[:MAX_AUTHORS_PER_WORK]:
                author = a.get("author") or {}
                aid = external_http(author.get("id", ""))
                name = (author.get("display_name") or "").strip()
                if not aid or len(name) < 4:
                    continue
                institutions = []
                for org in a.get("institutions") or []:
                    if org.get("display_name"):
                        institutions.append(org["display_name"][:180])
                for raw in a.get("raw_affiliation_strings") or []:
                    if isinstance(raw, str) and raw.strip() and not institutions:
                        institutions.append(raw.strip()[:180])
                if aid not in contributors:
                    contributors[aid] = {
                        "id": aid, "name": name[:150], "profile_url": aid,
                        "publication_affiliations": [],
                        "research_topics": [],
                        "evidence": [],
                        "contact_eligible": False,
                        "contact_status": "not_collected",
                        "verification_status": "publication_only",
                    }
                c = contributors[aid]
                c["publication_affiliations"] = list(dict.fromkeys(c["publication_affiliations"] + institutions))[:5]
                if topic not in c["research_topics"]:
                    c["research_topics"].append(topic)
                if len(c["evidence"]) < 4:
                    c["evidence"].append({"work_id": wid, "title": title[:200], "year": work["year"], "url": work["url"]})
    # Rank evidence-rich authors first. Stable tie-breaking makes diffs auditable.
    selected = sorted(contributors.values(), key=lambda c:(-len(c["evidence"]), c["name"].casefold(), c["id"]))[:MAX_CONTRIBUTORS]
    return works, selected, errors

def main() -> int:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    works, contributors, errors = discover()
    if not works:
        print("No usable responses: preserve existing discovery file", file=sys.stderr)
        return 1
    payload = {
        "schema_version": 1, "generated_at": now, "source": "OpenAlex public publication metadata",
        "description": "Publication bylines only. Not verified current employment, engineering licenses, contact details or invitation eligibility.",
        "topics": [name for name, _ in TERMS],
        "source_errors": errors,
        "work_count": len(works),
        "contributor_count": len(contributors),
        "contributors": contributors,
    }
    DEST.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Discovered", len(works), "works and", len(contributors), "public publication contributors")
    return 0

if __name__ == "__main__":
    sys.exit(main())
