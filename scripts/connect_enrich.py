#!/usr/bin/env python3
"""Publish validated professional research to the Oil & Gas Connect webpage.

The scheduled research agent performs public web searches. Immutable reports
are validated and merged here. Legacy OpenAlex-only attempts remain metadata
attempts and never count as professional-role verification.
"""
import json
from connect_professional_research import build_outputs, PROGRESS_PATH


def run():
    progress = build_outputs()[PROGRESS_PATH]
    print(json.dumps({"total": progress["total_records"],
                      "professional_attempts": progress["research_unique_attempted"],
                      "evidence_people": progress["professional_evidence_people"],
                      "evidence_records": progress["professional_evidence_records"],
                      "this_run": progress["professional_research_this_run"]}))


if __name__ == "__main__":
    run()
