# Oil & Gas Connect professional research

## Purpose and ownership

The project owner has authorized continuing research of the contacts already in the published Connect directory and automatic publication of supported professional role findings. The research task uses connected web search and GitHub tools. GitHub Actions validates the findings and rebuilds the files read by `connect.html`. The research task and the publication workflow have separate responsibilities.

The task researches up to 40 existing email records per run. It prioritizes instrumentation, control, measurement, metering and analyser leads at operators, starting with MRCSB, PPMSB and the wider PETRONAS group. Operators precede suppliers. Reserve up to a quarter of the batch for due retries while there are enough fresh records. Do not add an email address by guessing a company's naming convention, import additional mailbox records, or contact anyone. This task does not change the MongoDB integration, subscriptions, invitations or other site sections.

## One research run

1. Read this guide and the current `connect-data/professional-research-queue.json` from `Zux12/oilandgas-website`, branch `main`, through the GitHub connector. Read `connect-data/professional-research-state.json` when needed to exclude a record already handled by a more recent batch. Use the current queue in order, with a ceiling of 40 due email records. Work in smaller research groups if necessary, then submit one report containing only the records actually checked. If the queue is empty, inspect its eligibility information and the last workflow status; do not invent contacts to fill the batch.
2. Use the search guidance below for every selected person. Stop once the role and identity are adequately supported. Keep source notes in your own words.
3. Establish both the person's identity and the employer context. Inspect the source that states the role, keeping the role tied to the correct person. A list of attendees, a company's generic services, a paper's topic or a photo of a group is insufficient evidence of an individual's technical job title. Do not borrow another person's title from the same page. Prefer primary sources. Do not bypass login walls or access restrictions.
4. Record the exact supported professional role and a concise original summary of the evidence. Distinguish the source's date from the date checked. Leave the source date empty if it is genuinely unknown. Historical roles stay historical; an undated profile does not establish current employment. Only assign `Core I&C` when the evidence explicitly supports instrumentation, controls, measurement, metering or a comparably direct specialty. Use `I&C-Related` for an established related function and `Other Disciplines` for a supported different specialty. A broad title with insufficient specialty information may retain `Needs role verification` even when the title itself is supported.
5. Assign an honest outcome to every record actually researched: `supported`, `no_match`, `ambiguous` or `source_unavailable`. Do not report a blocked source as a completed verification. Keep existing accepted evidence when a later search finds nothing. Reuse a source for multiple existing records only when each identity match is established independently; do not guess that similarly named people or email aliases are the same person.
6. Submit one immutable batch JSON at `connect-data/research-batches/<UTC-timestamp>-<unique-run-id>.json` through the connected GitHub create-file action. Use a fresh run ID and filename. Do not rewrite existing batches or generated files directly. A connector commit to `main` triggers validation and publication. If a matching run ID already exists with identical content, treat it as already submitted; do not create duplicate attempts.
7. Check the triggered `connect-profile-enrichment.yml` run and the generated progress file. Confirm the batch ID appears in `professional-research-state.json` and that supported roles appear in `professional-role-evidence.json`. Verify a representative new role on the live directory when practical. If the workflow fails, inspect the failure and report the exact blocker; do not claim publication from the report commit alone.

Keep routine results in the webpage's Admin progress section. Notify the owner only if a persistent access or publication problem needs their action. Never send outreach, verification emails, invitations or calendar events.

## Search guidance

- Start with the queued `source_leads` and the most promising `source_types`. Inspect employer and refinery announcements, public LinkedIn profiles and posts, technical journals, conference papers, professional associations and speaker programmes. Search for the individual in relevant ISA, IEM, process automation, metering and analyser material. A single programme may document multiple people. Read each speaker's own entry.
- Combine `name_variants` with a specific `employer_terms` entry. Try full names first, then initials, common variants of Mohd or Muhammad, and forms without honorifics or bin and binti. For weak matches use a second available search engine, a plant name or a different source type. Try `specialty_terms` for context, then broaden the search if needed. All hints, including historical directory labels, are leads only.
- If an `alias_candidates` entry appears, check that both contacts represent the same person. The directory only suggests a link for compatible names, employer and historical context with the same mailbox across existing corporate domains. Reuse an inspected source once the identity is corroborated. Only submit selected contacts. Use separate records for different email addresses and record actual search counts as described below. Never infer that matching names or similar addresses alone establish identity.
- For a `retry`, read its prior notes, sources and suggested approach. Change the query or source family. Resolve ambiguous identities through site or project evidence. Seek an accessible independent source if an earlier link was blocked. For a refresh of an accepted role, look for more recent evidence and avoid replacing a more specific finding with a weaker one.
- Check the latest queue again if other batches arrived during research. Exclude contacts already handled since selection. Leave unsearched contacts untouched so the next run can pick them up. If any publication step is interrupted, check the existing batch and its workflow before attempting a second submission.

## Batch format

The validator is `scripts/connect_professional_research.py`. Its `validate_report` function is authoritative for the format. A batch has:

```json
{
  "schema_version": 1,
  "run_id": "unique-run-id",
  "researcher": "scheduled_web_research",
  "researched_at": "2026-12-10T03:00:00Z",
  "records": [
    {
      "email": "copy an existing queued email exactly",
      "name": "copy the queued name",
      "company": "copy the queued company",
      "outcome": "supported",
      "queries_checked": 2,
      "sources_checked": ["https://source.example/actual-page"],
      "notes": "Brief explanation of the result.",
      "evidence": {
        "verified_role": "Title explicitly supported by the source",
        "verified_discipline": "Supported specialty or an explicit unspecified note",
        "classification": "Core I&C",
        "verified_role_source": "https://source.example/actual-page",
        "verified_role_source_date": "2024-10-01",
        "role_verification_status": "Dated historical role evidence; current employment not reconfirmed",
        "evidence_summary": "Short original account of what the source establishes.",
        "identity_match_basis": "Specific matching name, employer and any corroborating context."
      }
    }
  ]
}
```

The example URLs and email placeholders above are illustrative and must never be submitted. `queries_checked` is an actual search count. `sources_checked` may be empty for a search yielding no usable page. Omit `evidence` for unsuccessful outcomes. Optional `secondary_sources` within evidence contains objects with `url`, `source_date` and `summary`. Never replace the actual source date with the date checked.

A source-driven discovery may have `queries_checked: 0` when its accepted supporting URL appears in `sources_checked`. Do not count the same search again merely because a person has a second email record. For an unresolved alias with no additional queries, provide `shared_research_with` containing the primary email from the same batch. The primary must match the same person, have positive searches or accepted source-driven evidence, and have the same outcome; aliases cannot introduce extra unchecked sources or chains of shared references. Run totals count actual searches and distinct checked source URLs separately.

## Discipline evidence from About / Perihal

Look for the person's public LinkedIn About (Perihal) section on each check. Search indexed text by name and employer, including the Malaysian spelling where relevant. A clearly identified public excerpt can support the words actually visible. Do not claim to have read a full page from a snippet. Never log in or attempt to bypass a restriction. If About is unavailable, use a professional biography, an experience description or a technical source that describes that individual's work. Distinguish About from headlines, posts, recommendations, directory entries and material by somebody else.

Match the person and employer independently before using the evidence. Summarise what the individual does. Use a concise established discipline name. For example, work with switchgear and instrument calibration can support **Electrical & Instrumentation**. Electrical work alone supports **Electrical Engineering**. When several specialties are plausible, choose their common field only if the evidence supports it. Leave the field empty when the evidence is too general. Never fill it from an email, historical department, education alone, an isolated keyword, an attendee list, a company description or a topic shared by a team. Never enter a certainty disclaimer as the label.

A report record can include the following optional object beside `outcome` and `sources_checked`. Use the exact profile URL inspected in `sources_checked`. Keep the source date empty when unknown. A new discipline must have a specific explanation of the work and an independent identity match. Add corroborating URLs to `sources_checked`. Keep summaries original and limited to relevant professional details.

```json
"discipline_evidence": {
  "label": "Electrical & Instrumentation",
  "source_type": "linkedin_about_excerpt",
  "source_url": "https://www.linkedin.com/in/example-profile",
  "source_date": "",
  "summary": "The person describes work on electrical switchgear and field instrument calibration.",
  "identity_match_basis": "The full name, employer and refinery named in the profile match the record."
}
```

Use `linkedin_about` only for a directly read About section, `linkedin_about_excerpt` for a clearly labelled indexed excerpt, `professional_bio` for a biography, `professional_profile` for another experience description or `technical_source` for documented individual technical duties. Never use the example URL. Limit labels to 100 characters and each explanation to 700.

- When a reliable source explicitly states a role, use `supported` and the complete role evidence as before. Add the independent discipline object when available. Keep any self-described or historical role clearly qualified.
- When the identity and specialty are established but a title search finds no supported appointment, use `no_match` for the title, omit `evidence` and include `discipline_evidence`. Record how the accessible text supports the specialty in the notes. The title will be checked again in seven days. This does not change the I&C classification, role counts or any previously accepted title.
- When the identity is ambiguous or no relevant source is accessible, omit the discipline object. Keep `ambiguous` and `source_unavailable` for those cases. A failed follow-up preserves earlier evidence. Do not use a weaker match to replace it.

The evidence feed stores discipline findings under `disciplines` separately from `profiles`. Directory and Admin counts refer to email records. The same person can have more than one record. The discipline evidence filter can show all sourced specialties, separate discipline records, LinkedIn About findings, or only people with a discipline and no sourced title.

## Queue and retries

The queue uses per-record attempt dates, not a position in a re-sorted list. Contacts with no professional research attempt receive first-pass priority. Unresolved or ambiguous records become eligible again after seven days; unavailable sources after one day; supported roles after 90 days. Records without enough identifying name information are counted separately. Previously stored academic searches and historical department recovery do not count as professional role verification.

The publication utility preserves the original reviewed evidence, merges accepted new evidence by an existing published email, and rejects batches with unknown contacts, mismatched identities, unsafe source URLs, invalid dates or incomplete evidence. A repeated batch is idempotent. Reports are imported in timestamp order and later no-match outcomes cannot erase an accepted role.

## Publication and visible status

The workflow runs on batch submissions and reconciles hourly. It writes:

- `professional-role-evidence.json`: sourced roles and independent discipline findings.
- `professional-research-state.json`: per-record outcomes, retry dates and processed batch IDs.
- `professional-research-queue.json`: the next records eligible for research.
- `contact-enrichment.json`: compatibility overlay, retaining historical and scholarly information separately.
- `enrichment-progress.json`: counts of real professional attempts, accepted roles and unresolved outcomes.

`connect.html` applies the new evidence to the existing directory and refreshes every five minutes while visible. It reads the two changing evidence/progress files from the public repository, with the published website copy as fallback. This allows data updates to appear even when a GitHub Pages rebuild is delayed. Source dates, summaries and identity-match notes are visible in each supported profile. Counters for actual loaded profiles are calculated from those profiles, not from a hardcoded batch total.

Useful local commands are `python scripts/connect_professional_research.py queue --limit 40`, `import --input <report.json>`, `rebuild`, and `validate`. The compatibility command `python scripts/connect_enrich.py` rebuilds the publication; the scheduled research task performs the web searches.

## How the dashboard counts progress

The research progress percentage counts email records with at least one professional check. The remaining balance is split into searchable first checks, names requiring more identifying details, and earlier sourced records awaiting a future refresh. Remaining time covers the searchable first checks only. It uses the number of first checks in scheduled reports per elapsed hourly slot, including gaps, over the most recent 24 slots or the shorter available history. Estimates need at least three elapsed slots. Manual pilots and repeat checks do not increase the forecast pace.

Daily totals use Malaysia time. Checked records are distinct emails. New Core I&C and I&C-related counts are people with their first supported role in that category on the indicated date, excluding previously sourced aliases. Person keys are for counting only. The latest profiles list shows each person once. The overall match rate uses each record's latest outcome. The automated match rate uses all scheduled attempts and excludes manual research. Missing evidence on a later check does not remove previously accepted evidence.
