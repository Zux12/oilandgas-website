"""Exercise Malaysian daily reporting, deduplication and scheduled throughput."""
import datetime as dt
import unittest
from scripts.connect_research_metrics import enrich_progress


class MetricsTests(unittest.TestCase):
    def stats(self, rows):
        directory = {email: {"name": person, "company": "MRCSB"} for email, person in
                     [("a", "Alpha"), ("alias", "Alpha"), ("b", "Beta"), ("c", "Charlie"),
                      ("legacy", "Delta"), ("short", "S"), ("untouched", "Echo")]}
        legacy = {"legacy": {"classification": "Core I&C"}}
        reports, contacts, accepted = [], {}, dict(legacy)
        for idx, (stamp, scheduled, items) in enumerate(rows):
            records = []
            for email, category in items:
                row = {"email": email, "outcome": "supported" if category else "no_match"}
                if category:
                    row["evidence"] = {"classification": category}
                    accepted[email] = row["evidence"]
                records.append(row)
                contacts[email] = row["outcome"]
            reports.append({"run_id": str(idx), "researched_at": "2026-12-10T" + stamp + ":00Z",
                            "records": records, "researcher": "scheduled_web_research" if scheduled else "interactive_web_research"})
        state = {"contacts": contacts, "processed_batches": {r["run_id"]: "hash" for r in reports}}
        progress = {"last_professional_research_at": reports[-1]["researched_at"] if reports else None,
                    "research_status_counts": {x: list(contacts.values()).count(x) for x in
                                               ("no_match", "ambiguous", "supported", "source_unavailable")}}
        enrich_progress(progress, directory, state, accepted, reports + reports, dt.datetime.now(dt.timezone.utc),
                        person_key=lambda name, company: (name, company), ineligible=["short"], legacy=legacy)
        return progress["research_dashboard"]

    def test_midnight_myt_and_previously_known_person(self):
        d = self.stats([("15:57", True, [("a","Core I&C")]),
                        ("16:59", True, [("alias", "Core I&C"), ("b", "I&C-Related")]),
                        ("17:59", False, [("c", "Core I&C"), ("b", "I&C-Related")])])
        self.assertEqual(d["myt_date"], "2026-12-11")
        self.assertEqual((d["checked_today"], d["core_today"], d["related_today"]), (3,1,1))
        self.assertEqual((d["scheduled_attempts"], d["scheduled_supported"]), (3,3))
        self.assertEqual((d["eligible_remaining"],d["legacy_covered"],d["name_review_remaining"]), (1,1,1))

    def test_count_missed_hour_but_exclude_retries_and_pilots_from_speed(self):
        d = self.stats([("02:03", True, [("a", None)]), ("02:26", False, [("b", "I&C-Related")]),
                        ("03:58", True, [("a", "Core I&C"), ("c", None)])])
        self.assertEqual((d["observation_hours"],d["observed_first_checks"]), (3,2))
        self.assertEqual(d["observed_records_per_day"],16)
        self.assertEqual(d["scheduled_match_pct"], 33.33)
        self.assertEqual(d["overall_match_pct"],66.67)
        self.assertEqual(d["unresolved"],1)
        self.assertEqual(d["estimated_days"],1)

    def test_no_scheduled_data_no_forecast(self):
        d = self.stats([("09:00", False, [("b", "Core I&C")])])
        self.assertIsNone(d["scheduled_match_pct"])
        self.assertIsNone(d["estimated_days"])
        self.assertIsNone(d["estimated_finish_myt"])
        self.assertIsNone(self.stats([])["overall_match_pct"])

    def test_expired_history_does_not_inflate_recent_pace(self):
        d = self.stats([("00:01", True, [("a", None)]), ("23:59", True, [("a", None)])])
        self.assertEqual(d["observation_hours"],24)
        self.assertEqual(d["observed_first_checks"],0)
        self.assertIsNone(d["estimated_days"])
