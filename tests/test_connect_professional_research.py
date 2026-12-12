"""Behavioural tests for accepting evidence and resuming professional research."""
import copy
import datetime as dt
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import connect_professional_research as research

NOW = dt.datetime(2026, 12, 10, 3, 0, tzinfo=research.UTC)
SOURCE = "https://example.org/conference/technical-speakers"


class ResearchTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.rows = [
            {"email": "alpha@example.org", "name": "Ts. Alpha Bin Engineer", "company": "MRCSB", "classification": "Needs role verification"},
            {"email": "bravo@example.org", "name": "Bravo Engineer", "company": "PETRONAS", "classification": "Other Disciplines"},
            {"email": "charlie@example.org", "name": "Charlie Engineer", "company": "Emerson", "classification": "Needs role verification"},
            {"email": "delta@example.org", "name": "Delta Engineer", "company": "Independent", "classification": "Needs role verification"},
            {"email": "short@example.org", "name": "Short", "company": "PETRONAS", "classification": "Needs role verification"},
        ]
        self.put("connect-data/contact-directory-manifest.json", {
            "email_source_files": ["connect-data/people.json", "connect-data/duplicates.json"],
            "classification_file": "connect-data/classes.json",
            "instrument_override_file": "connect-data/instrument.json",
            "gts_ic_override_file": "connect-data/gts.json",
        })
        self.put("connect-data/people.json", {"records": self.rows})
        self.put("connect-data/duplicates.json", {"records": [{**self.rows[0], "classification": "Other Disciplines"}]})
        self.put("connect-data/classes.json", {"records": [{"email": "alpha@example.org", "classification": "Other Disciplines"}]})
        self.put("connect-data/instrument.json", {"emails": ["bravo@example.org"]})
        self.put("connect-data/gts.json", {"emails": []})

    def tearDown(self):
        self.temporary.cleanup()

    def put(self, path, value):
        research.write_json(self.root, path, value)

    def report(self, outcome="supported", run_id="test-run-0001", email="alpha@example.org"):
        person = next(p for p in self.rows if p["email"] == email)
        item = {"email": email, "name": person["name"], "company": person["company"],
                "outcome": outcome, "queries_checked": 2, "sources_checked": [SOURCE] if outcome == "supported" else [],
                "notes": "Checked the publicly available professional sources."}
        if outcome == "supported":
            item["evidence"] = {"verified_role": "Principal Instrument Engineer (documented 2023)",
                                "verified_discipline": "Instrumentation and control", "classification": "Core I&C",
                                "verified_role_source": SOURCE, "verified_role_source_date": "2023-06",
                                "role_verification_status": "Historical professional role supported; current employment unconfirmed",
                                "evidence_summary": "The conference biography names the instrumentation role and employer.",
                                "identity_match_basis": "Full name and matching MRCSB affiliation in the speaker biography."}
        return {"schema_version": 1, "run_id": run_id, "researcher": "scheduled_web_research",
                "researched_at": research.iso(NOW), "records": [item]}

    def save_report(self, report):
        path = "connect-data/research-batches/" + report["run_id"] + ".json"
        self.put(path, report)
        return self.root / path

    def test_classification_and_deduplication_match_webpage_precedence(self):
        directory, rows = research.load_directory(self.root)
        self.assertEqual(len(directory), 5)
        self.assertEqual(rows, 6)
        self.assertEqual(directory["alpha@example.org"]["classification"], "Needs role verification")
        self.assertEqual(directory["bravo@example.org"]["classification"], "Core I&C")

    def test_supported_role_is_published_and_survives_idempotent_rebuild(self):
        self.save_report(self.report())
        first = research.build_outputs(self.root, now=NOW)
        second = research.build_outputs(self.root, now=NOW)
        self.assertEqual(first, second)
        profile = second[research.ENRICHMENT_PATH]["profiles"]["alpha@example.org"]
        self.assertEqual(profile["classification"], "Core I&C")
        self.assertIn("Principal Instrument Engineer", profile["verified_role"])
        self.assertEqual(second[research.STATE_PATH]["contacts"]["alpha@example.org"]["attempt_count"], 1)
        progress = second[research.PROGRESS_PATH]
        self.assertEqual(progress["research_unique_attempted"], 1)
        self.assertEqual(progress["professional_evidence_people"], 1)
        self.assertEqual(progress["previously_needs_role_verification_resolved"], 1)

    def test_wrong_person_is_rejected_before_any_file_is_replaced(self):
        initial = {"schema_version": 1, "profiles": {"alpha@example.org": {"existing": True}}}
        self.put(research.ENRICHMENT_PATH, initial)
        report = self.report()
        report["records"][0]["name"] = "Different Person"
        self.save_report(report)
        with self.assertRaisesRegex(ValueError, "identity"):
            research.build_outputs(self.root, now=NOW)
        self.assertEqual(research.read_json(self.root, research.ENRICHMENT_PATH), initial)
        self.assertFalse((self.root / research.EVIDENCE_PATH).exists())

    def test_mismatched_evidence_name_and_unchecked_source_rejected(self):
        directory, _ = research.load_directory(self.root)
        report = self.report()
        report["records"][0]["evidence"]["name"] = "Someone Else"
        with self.assertRaisesRegex(ValueError, "different person"):
            research.validate_report(report, directory, NOW)
        report = self.report()
        report["records"][0]["sources_checked"] = []
        with self.assertRaisesRegex(ValueError, "actually checked"):
            research.validate_report(report, directory, NOW)

    def test_missing_identity_basis_and_unresolved_with_evidence_rejected(self):
        directory, _ = research.load_directory(self.root)
        report = self.report()
        del report["records"][0]["evidence"]["identity_match_basis"]
        with self.assertRaisesRegex(ValueError, "identity_match_basis"):
            research.validate_report(report, directory, NOW)
        report = self.report()
        report["records"][0]["outcome"] = "ambiguous"
        with self.assertRaisesRegex(ValueError, "Unresolved"):
            research.validate_report(report, directory, NOW)

    def test_no_match_is_an_attempt_but_not_verified(self):
        self.save_report(self.report("no_match"))
        outputs = research.build_outputs(self.root, now=NOW)
        self.assertEqual(outputs[research.EVIDENCE_PATH]["profiles"], {})
        self.assertEqual(outputs[research.PROGRESS_PATH]["research_unique_attempted"], 1)
        self.assertEqual(outputs[research.PROGRESS_PATH]["professional_evidence_people"], 0)
        self.assertEqual(outputs[research.PROGRESS_PATH]["research_status_counts"]["no_match"], 1)
        self.assertEqual(outputs[research.STATE_PATH]["contacts"]["alpha@example.org"]["next_check_at"], research.iso(NOW + dt.timedelta(days=7)))

    def test_source_failure_gets_short_retry_and_does_not_erase_supported_role(self):
        self.save_report(self.report())
        research.build_outputs(self.root, now=NOW)
        failed = self.report("source_unavailable", "test-run-0002")
        failed["researched_at"] = research.iso(NOW + dt.timedelta(hours=1))
        self.save_report(failed)
        outputs = research.build_outputs(self.root, now=NOW + dt.timedelta(hours=1))
        self.assertEqual(outputs[research.PROGRESS_PATH]["professional_evidence_people"], 1)
        contact = outputs[research.STATE_PATH]["contacts"]["alpha@example.org"]
        self.assertEqual(contact["outcome"], "source_unavailable")
        self.assertEqual(contact["next_check_at"], research.iso(NOW + dt.timedelta(days=1, hours=1)))
        self.assertEqual(contact["attempt_count"], 2)

    def test_queue_moves_on_and_incomplete_names_are_separate(self):
        self.save_report(self.report("no_match"))
        outputs = research.build_outputs(self.root, now=NOW)
        queued = outputs[research.QUEUE_PATH]["records"]
        self.assertNotIn("alpha@example.org", [r["email"] for r in queued])
        self.assertNotIn("short@example.org", [r["email"] for r in queued])
        self.assertEqual(outputs[research.PROGRESS_PATH]["research_name_review_required"], 1)
        self.assertNotIn("short@example.org", outputs[research.STATE_PATH]["contacts"])

    def test_due_retries_do_not_starve_first_attempts(self):
        directory, _ = research.load_directory(self.root)
        state = {"contacts": {"alpha@example.org": {"next_check_at": research.iso(NOW - dt.timedelta(days=1)), "outcome": "no_match", "attempted_at": research.iso(NOW - dt.timedelta(days=8))}}}
        queue, _ = research.research_queue(directory, state, {}, NOW, 4)
        self.assertEqual(len(queue), 4)
        self.assertEqual(len({row["email"] for row in queue}), 4)
        self.assertIn("alpha@example.org", [row["email"] for row in queue])
        self.assertIn("delta@example.org", [row["email"] for row in queue])

    def test_legacy_metadata_checks_are_not_professional_checks(self):
        self.put(research.ENRICHMENT_PATH, {"profiles": {"alpha@example.org": {"last_researched_at": "2026-12-09", "scholarly_profile_url": "https://openalex.org/A123"}}})
        outputs = research.build_outputs(self.root, now=NOW)
        progress = outputs[research.PROGRESS_PATH]
        self.assertEqual(progress["legacy_metadata_unique_attempted"], 1)
        self.assertEqual(progress["research_unique_attempted"], 0)
        self.assertEqual(progress["professional_evidence_people"], 0)

    def test_known_job_title_can_keep_unresolved_specialty(self):
        report = self.report()
        evidence = report["records"][0]["evidence"]
        evidence["verified_role"] = "Principal Engineer (documented 2023)"
        evidence["verified_discipline"] = "Technical specialty not stated in the source"
        evidence["classification"] = "Needs role verification"
        self.save_report(report)
        outputs = research.build_outputs(self.root, now=NOW)
        progress = outputs[research.PROGRESS_PATH]
        self.assertEqual(progress["professional_evidence_people"], 1)
        self.assertEqual(progress["previously_needs_role_verification_resolved"], 0)
        self.assertEqual(progress["reclassified_records"], 0)
        self.assertEqual(outputs[research.ENRICHMENT_PATH]["profiles"]["alpha@example.org"]["classification"], "Needs role verification")

    def test_resolution_count_uses_actual_directory_rows_not_legacy_counter(self):
        evidence = {"verified_role": "Instrument Engineer (historical)", "classification": "Core I&C",
                    "verified_role_source": SOURCE, "checked_at": "2026-12-09"}
        self.put(research.LEGACY_PATH, {"previously_needs_role_verification_resolved": 3,
                                      "profiles": {"alpha@example.org": evidence, "bravo@example.org": evidence}})
        output = research.build_outputs(self.root, now=NOW)
        # Alpha changes from Needs; Bravo is already Core through an override.
        self.assertEqual(output[research.PROGRESS_PATH]["professional_evidence_records"], 2)
        self.assertEqual(output[research.PROGRESS_PATH]["previously_needs_role_verification_resolved"], 1)

    def test_legacy_batch_and_date_survive_new_professional_attempts(self):
        self.put(research.PROGRESS_PATH, {"schema_version": 1, "updated_at": "2026-12-09", "research_attempted_this_run": 35})
        self.save_report(self.report("no_match"))
        initial = research.build_outputs(self.root, now=NOW)
        second = research.build_outputs(self.root, now=NOW + dt.timedelta(hours=1))
        for outputs in (initial, second):
            progress = outputs[research.PROGRESS_PATH]
            self.assertEqual(progress["legacy_metadata_last_batch"], 35)
            self.assertEqual(progress["legacy_metadata_updated_at"], "2026-12-09")
            self.assertEqual(progress["professional_research_this_run"]["attempted"], 1)

    def test_noop_hourly_rebuild_preserves_all_output_contents(self):
        self.save_report(self.report())
        initial = research.build_outputs(self.root, now=NOW)
        second = research.build_outputs(self.root, now=NOW + dt.timedelta(hours=1))
        self.assertEqual(initial, second)

    def test_empty_manifest_cannot_destroy_previous_data(self):
        self.put("connect-data/contact-directory-manifest.json", {"email_source_files": []})
        self.put(research.ENRICHMENT_PATH, {"sentinel": "preserve"})
        with self.assertRaisesRegex(ValueError, "refusing"):
            research.build_outputs(self.root, now=NOW)
        self.assertEqual(research.read_json(self.root, research.ENRICHMENT_PATH), {"sentinel": "preserve"})

    def test_invalid_and_future_dates_rejected_unknown_source_date_allowed(self):
        directory, _ = research.load_directory(self.root)
        report = self.report()
        report["records"][0]["evidence"]["verified_role_source_date"] = ""
        research.validate_report(report, directory, NOW)
        for invalid in ("2026-13-01", "2027-01-01", "yesterday"):
            report["records"][0]["evidence"]["verified_role_source_date"] = invalid
            with self.assertRaises(ValueError):
                research.validate_report(report, directory, NOW)
        report = self.report()
        report["researched_at"] = "2027-01-01T00:00:00Z"
        with self.assertRaisesRegex(ValueError, "future"):
            research.validate_report(report, directory, NOW)

    def test_modified_imported_report_is_rejected_and_validation_does_not_write(self):
        report = self.report()
        self.save_report(report)
        outputs = research.build_outputs(self.root, now=NOW, persist=False)
        self.assertFalse((self.root / research.STATE_PATH).exists())
        research.build_outputs(self.root, now=NOW)
        report["records"][0]["notes"] = "changed"
        self.save_report(report)
        with self.assertRaisesRegex(ValueError, "run_id was changed"):
            research.build_outputs(self.root, now=NOW)

    def test_nonpublic_sources_and_fabricated_attempts_are_rejected(self):
        directory, _ = research.load_directory(self.root)
        for url in ("http://example.org/profile", "https://127.0.0.1/profile", "https://host.internal/profile", "javascript:alert(1)"):
            report = self.report()
            report["records"][0]["sources_checked"] = [url]
            report["records"][0]["evidence"]["verified_role_source"] = url
            with self.assertRaises(ValueError):
                research.validate_report(report, directory, NOW)
        report = self.report("no_match")
        report["records"][0]["queries_checked"] = 0
        with self.assertRaisesRegex(ValueError, "positive"):
            research.validate_report(report, directory, NOW)

    def test_source_driven_supported_role_needs_no_additional_search_query(self):
        report = self.report()
        report["records"][0]["queries_checked"] = 0
        self.save_report(report)
        output = research.build_outputs(self.root, now=NOW)
        last = output[research.PROGRESS_PATH]["professional_research_this_run"]
        self.assertEqual(last["supported"], 1)
        self.assertEqual(last["queries_checked"], 0)
        self.assertEqual(last["unique_source_urls_checked"], 1)

    def test_email_alias_can_share_research_without_inflating_queries(self):
        alias = {**self.rows[0], "email": "alpha-alias@example.org", "name": "Alpha Engineer"}
        self.put("connect-data/duplicates.json", {"records": [alias]})
        report = self.report("no_match")
        primary = report["records"][0]
        report["records"].append({**copy.deepcopy(primary), "email": alias["email"], "name": alias["name"],
                                  "queries_checked": 0, "shared_research_with": primary["email"]})
        self.save_report(report)
        output = research.build_outputs(self.root, now=NOW)
        last = output[research.PROGRESS_PATH]["professional_research_this_run"]
        self.assertEqual(last["attempted"], 2)
        self.assertEqual(last["queries_checked"], 2)
        self.assertEqual(output[research.STATE_PATH]["contacts"][alias["email"]]["shared_research_with"], primary["email"])

    def test_shared_research_rejects_other_person_missing_primary_and_chains(self):
        directory, _ = research.load_directory(self.root)
        report = self.report("no_match")
        other = self.report("no_match", email="charlie@example.org")["records"][0]
        other.update(queries_checked=0, shared_research_with="alpha@example.org")
        report["records"].append(other)
        with self.assertRaisesRegex(ValueError, "different person"):
            research.validate_report(report, directory, NOW)
        report["records"][1]["shared_research_with"] = "missing@example.org"
        with self.assertRaisesRegex(ValueError, "primary record"):
            research.validate_report(report, directory, NOW)
        report["records"][1]["shared_research_with"] = "alpha@example.org"
        report["records"][0]["shared_research_with"] = "charlie@example.org"
        with self.assertRaisesRegex(ValueError, "no chains"):
            research.validate_report(report, directory, NOW)

    def test_alias_can_share_zero_query_source_driven_primary(self):
        alias = {**self.rows[0], "email": "alpha-alias@example.org"}
        self.put("connect-data/duplicates.json", {"records": [alias]})
        report = self.report()
        primary = report["records"][0]
        primary["queries_checked"] = 0
        report["records"].append({**copy.deepcopy(primary), "email": alias["email"], "shared_research_with": primary["email"]})
        self.save_report(report)
        output = research.build_outputs(self.root, now=NOW)
        last = output[research.PROGRESS_PATH]["professional_research_this_run"]
        self.assertEqual(last["attempted"], 2)
        self.assertEqual(last["queries_checked"], 0)
        self.assertEqual(last["unique_source_urls_checked"], 1)
        self.assertEqual(output[research.PROGRESS_PATH]["professional_evidence_people"], 1)

    def discipline_report(self, outcome="no_match", kind="professional_bio", url=SOURCE):
        report = self.report(outcome)
        row = report["records"][0]
        if url not in row["sources_checked"]:
            row["sources_checked"].append(url)
        row["discipline_evidence"] = {
            "label": "Electrical & Instrumentation", "source_type": kind,
            "source_url": url, "source_date": "2023-06",
            "summary": "Maintained switchgear and calibrated field instruments at the refinery.",
            "identity_match_basis": "Full name and MRCSB refinery affiliation match the contact.",
        }
        return report

    def test_discipline_without_title_keeps_role_open_and_retry_due(self):
        report = self.discipline_report(kind="linkedin_about", url="https://my.linkedin.com/in/alpha-engineer/")
        self.save_report(report)
        output = research.build_outputs(self.root, now=NOW)
        self.assertEqual(output, research.build_outputs(self.root, now=NOW + dt.timedelta(hours=1)))
        email = self.rows[0]["email"]
        evidence = output[research.EVIDENCE_PATH]
        self.assertNotIn(email, evidence["profiles"])
        detail = evidence["disciplines"][email]
        self.assertEqual(detail["label"], "Electrical & Instrumentation")
        self.assertEqual(detail["checked_at"], research.iso(NOW))
        self.assertEqual(detail["source_date"], "2023-06")
        self.assertEqual(output[research.ENRICHMENT_PATH]["profiles"][email]["discipline_evidence"], detail)
        self.assertEqual(output[research.STATE_PATH]["contacts"][email]["next_check_at"], research.iso(NOW + dt.timedelta(days=7)))
        progress = output[research.PROGRESS_PATH]
        self.assertEqual(progress["discipline_evidence_records"], 1)
        self.assertEqual(progress["discipline_only_records"], 1)
        self.assertEqual(progress["research_status_counts"]["no_match"], 1)
        self.assertEqual(progress["research_dashboard"]["scheduled_supported"], 0)
        self.assertEqual(progress["professional_evidence_records"], 0)
        self.assertEqual(progress["previously_needs_role_verification_resolved"], 0)
        self.assertEqual(progress["reclassified_records"], 0)

    def test_no_match_preserves_independent_discipline_and_accepted_role(self):
        self.save_report(self.discipline_report("supported", "professional_profile", "https://example.org/profile/alpha"))
        before = research.build_outputs(self.root, now=NOW)[research.EVIDENCE_PATH]
        later = NOW + dt.timedelta(days=90)
        retry = self.report("no_match", "test-run-0002")
        retry["researched_at"] = research.iso(later)
        self.save_report(retry)
        output = research.build_outputs(self.root, now=later)
        for key in ("profiles", "disciplines"):
            self.assertEqual(output[research.EVIDENCE_PATH][key], before[key])
        profile = output[research.ENRICHMENT_PATH]["profiles"][self.rows[0]["email"]]
        self.assertEqual(profile["classification"], "Core I&C")
        self.assertEqual(profile["verified_discipline"], "Instrumentation and control")
        self.assertEqual(profile["discipline_evidence"]["label"], "Electrical & Instrumentation")
        self.assertEqual(output[research.PROGRESS_PATH]["discipline_only_records"], 0)

    def test_discipline_requires_matched_identity_and_checked_evidence(self):
        directory, _ = research.load_directory(self.root)
        for kind in ("professional_bio", "professional_profile", "technical_source"):
            research.validate_report(self.discipline_report(kind=kind), directory, NOW)
        for outcome in ("ambiguous", "source_unavailable"):
            with self.subTest(outcome=outcome), self.assertRaises(ValueError):
                research.validate_report(self.discipline_report(outcome), directory, NOW)
        for field, value in (("label", "unsure"), ("source_type", "guess"), ("summary", " "),
                             ("identity_match_basis", ""), ("source_date", "2027-01"),
                             ("source_url", "https://example.org/unchecked")):
            report = self.discipline_report()
            report["records"][0]["discipline_evidence"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                research.validate_report(report, directory, NOW)

    def test_localised_linkedin_about_keeps_the_checked_url(self):
        directory, _ = research.load_directory(self.root)
        for suffix in ("/it", "/it/"):
            url = "https://it.linkedin.com/in/alpha-engineer" + suffix
            report = self.discipline_report(kind="linkedin_about_excerpt", url=url)
            _, rows = research.validate_report(report, directory, NOW)
            self.assertEqual(rows[0]["discipline_evidence"]["source_url"], url)

    def test_linkedin_about_requires_an_actual_linkedin_profile_url(self):
        directory, _ = research.load_directory(self.root)
        for url in ("https://linkedin.com.example.org/in/alpha", "https://notlinkedin.com/in/alpha",
                    "https://www.linkedin.com/posts/alpha", "https://www.linkedin.com/in/",
                    "https://it.linkedin.com/in/alpha/it/posts", "https://it.linkedin.com/in/alpha/posts",
                    "https://it.linkedin.com/in/alpha/12", "https://it.linkedin.com/in//it"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                research.validate_report(self.discipline_report(kind="linkedin_about", url=url), directory, NOW)


if __name__ == "__main__":
    unittest.main()
