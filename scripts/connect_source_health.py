#!/usr/bin/env python3
"""Check official company links for Oil & Gas Connect.

Only checks the seed organisation homepages; does not scrape profiles,
collect emails, follow LinkedIn links or modify editorial verification status.
Run from repository root.
"""
from __future__ import annotations
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "connect-data" / "companies.json"
DEST = ROOT / "connect-data" / "source-health.json"

def check(url: str) -> dict:
    parts = urlparse(url)
    if parts.scheme != "https" or not parts.hostname:
        return {"status": "invalid_url", "http_status": None}
    request = Request(url, method="HEAD", headers={"User-Agent": "OilGasConnectLinkHealth/0.1 (link monitoring only)"})
    try:
        with urlopen(request, timeout=9) as response:
            return {"status": "reachable", "http_status": response.status}
    except HTTPError as exc:
        if exc.code in (403, 405, 429):
            return {"status": "unconfirmed", "http_status": exc.code}
        return {"status": "check_failed", "http_status": exc.code}
    except (URLError, TimeoutError, OSError):
        return {"status": "unconfirmed", "http_status": None}

def main():
    data = json.loads(SOURCE.read_text(encoding="utf-8"))
    checked_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    results = []
    for company in data.get("companies", []):
        website = company.get("website", "")
        result = check(website)
        results.append({"company_id": company["id"], "website": website, **result})
    payload = {
        "schema_version": 1,
        "checked_at": checked_at,
        "note": "Automated link-health signals only. A blocked HEAD request does not imply a company or website is unavailable.",
        "results": results,
    }
    DEST.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("Checked", len(results), "official website candidates")

if __name__ == "__main__":
    main()
