"""End-to-end tests of Connect's search ordering, alias hints and retry behaviour."""
import datetime as dt
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import connect_professional_research as research

NOW = dt.datetime(2026, 12, 10, 9, 0, tzinfo=research.UTC)
SOURCE = "https://example.org/events/technical-agenda"
CORE = "Core I&C"
OPEN = "Needs role verification"


def contact(label, company="MRCSB", classification=OPEN, role="", name=None, **other):
    return {"email": label + "@petronas.com", "name": name or "Engineer " + label,
            "company": company, "classification": classification, "role": role, "discipline": "", **other}


def queue(rows, contacts=None, evidence=None, limit=40):
    return research.research_queue({row["email"]: row for row in rows}, {"contacts": contacts or {}},
                                   evidence or {}, NOW, limit=limit)[0]


class QueueTests(unittest.TestCase):
    def test_operator_instrumentation_before_unknowns_and_suppliers(self):
        rows = [contact("aaa"), contact("bbb", "Emerson — PPMSB project", CORE),
                contact("ccc", "PETRONAS", CORE), contact("ddd", "PPMSB", CORE),
                contact("eee", "ExxonMobil", role="Flow measurement and gas metering specialist"),
                contact("fff", "PETRONAS", role="Technical supervisor", discipline="Process analyzers")]
        result = queue(rows)
        self.assertEqual([r["email"] for r in result], [rows[i]["email"] for i in (3, 2, 5, 4, 0, 1)])
        self.assertEqual(result[2]["specialty_terms"], ["analyser / analyzer"])
        self.assertEqual(result[3]["classification"], OPEN)  # Ranking does not assert a title.

    def test_nontechnical_and_negated_signals_do_not_confer_core_priority(self):
        roles = ["Recruitment contact for an instrumentation job", "LEO/PLC",
                 "Mechanical equipment maintenance; not I&C", "Coordinator; I&C specialty unverified"]
        for role in roles:
            self.assertEqual(queue([contact("alpha", role=role)])[0]["specialty_terms"], [])

    def test_malaysian_name_variants_and_site_terms_never_replace_the_original(self):
        row = contact("alpha", name="Ir. Ts. M. Nizam B. Ahmad", role="ENG/MRCSB")
        result = queue([row])[0]
        self.assertEqual(row["name"], result["name"])
        self.assertIn("Mohd Nizam Ahmad", result["name_variants"])
        self.assertIn("M Nizam Bin Ahmad", result["name_variants"])
        self.assertIn("PETRONAS", result["employer_terms"])
        self.assertIn("Malaysian Refining Company", result["employer_terms"])
        self.assertIn("Siti Binti Zain", research.name_variants("Dr Siti Bt Zain"))

    def test_corporate_aliases_share_a_research_hint_only_when_compatible(self):
        primary = contact("alpha", name="Ts. Zain B Ahmad", role="ENG/MRCSB")
        alias = {**primary, "name": "Zain Ahmad", "email": primary["email"] + ".my"}
        another = {**primary, "email": "different@petronas.com.my"}
        result = queue([primary, alias, another])
        self.assertEqual(len(result), 3)
        by_email = {item["email"]: item for item in result}
        self.assertEqual(by_email[primary["email"]]["alias_candidates"],
                         [{"email": alias["email"], "in_batch": True}])
        self.assertNotIn("alias_candidates", by_email[another["email"]])
        for different in ({"company": "PPMSB"}, {"name": "Other Name"}, {"role": "HR/MRCSB"}):
            separate = queue([primary, {**alias, **different}])
            self.assertFalse(any("alias_candidates" in r for r in separate))

    def test_prior_alias_has_source_lead_without_requeueing_or_creating_evidence(self):
        primary = contact("alpha", role="ENG/MRCSB")
        alias = {**primary, "email": primary["email"] + ".my"}
        accepted = {primary["email"]: {"checked_at": research.iso(NOW), "verified_role_source": SOURCE}}
        result = queue([primary, alias], evidence=accepted)
        self.assertEqual([r["email"] for r in result], [alias["email"]])
        self.assertEqual(result[0]["source_leads"], [SOURCE])
        self.assertFalse(result[0]["alias_candidates"][0]["in_batch"])
        self.assertNotIn(alias["email"], accepted)
        self.assertNotIn("evidence", result[0])

    def test_blocked_and_ambiguous_retries_have_distinct_context_and_sources(self):
        blocked = contact("blocked", source_url=SOURCE)
        ambiguous = contact("ambiguous")
        wait = contact("wait", classification=CORE)
        base = {"next_check_at": research.iso(NOW), "sources_checked": [SOURCE], "notes": "No exact job title"}
        contacts = {blocked["email"]: {**base, "outcome": "source_unavailable"},
                    ambiguous["email"]: {**base, "outcome": "ambiguous"},
                    wait["email"]: {**base, "outcome": "no_match", "next_check_at": research.iso(NOW + dt.timedelta(hours=1))}}
        result = queue([blocked, ambiguous, wait], contacts=contacts)
        self.assertEqual(len(result), 2)
        a = next(row for row in result if row["email"] == blocked["email"])
        b = next(row for row in result if row["email"] == ambiguous["email"])
        self.assertEqual(a["source_leads"], [])
        self.assertEqual(a["retry"]["previous_sources"], [SOURCE])
        self.assertNotEqual(a["retry"]["approach"], b["retry"]["approach"])
        self.assertNotEqual(a["source_types"][0], b["source_types"][0])

    def test_forty_record_cap_and_retry_reserve_keep_first_pass_advancing(self):
        rows = [contact("name" + str(i)) for i in range(80)]
        contacts = {r["email"]: {"outcome": "no_match", "next_check_at": research.iso(NOW)}
                    for r in rows[:30]}
        result = queue(rows, contacts, limit=100)
        self.assertEqual(len({row["email"] for row in result}), 40)
        self.assertEqual(sum("retry" in row for row in result), 10)
        self.assertEqual(len(queue(rows, contacts, limit=1)), 1)
        self.assertEqual(len(queue(rows[:5], contacts)), 5)

    def test_cli_import_preserves_prior_reports_for_dashboard_and_counts_each_run_once(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            saved = "connect-data/research-batches/saved.json"
            incoming = "new.json"
            rows = [contact("alpha"), contact("bravo")]
            research.write_json(root, "connect-data/contact-directory-manifest.json",
                                {"email_source_files": ["connect-data/contacts.json"], "classification_file": "classes.json"})
            research.write_json(root, "connect-data/contacts.json", {"records": rows})
            research.write_json(root, "classes.json", {"records": []})
            for index, path in enumerate((saved, incoming)):
                report = {"run_id": "batch-" + str(index), "schema_version": 1,
                          "researcher": "scheduled_web_research", "researched_at": research.iso(NOW),
                          "records": [{**rows[index], "outcome": "no_match", "queries_checked": 2}]}
                research.write_json(root, path, report)
            result = research.build_outputs(root, now=NOW, persist=False, import_paths=[root / incoming, root / saved])
            self.assertEqual(result[research.PROGRESS_PATH]["research_dashboard"]["scheduled_attempts"], 2)
            self.assertEqual(result[research.QUEUE_PATH]["batch_size"], 40)
            self.assertEqual(result[research.PROGRESS_PATH]["professional_research_batch_size"], 40)


if __name__ == "__main__":
    unittest.main()
