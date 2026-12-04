# Oil & Gas Connect — Data Architecture (v1.2)

## Scope
This repository is publicly readable. Only company information and explicitly public professional business directory contacts may appear here. User-authorized, source-attributed, already-published operator work emails can be saved to the GitHub directory. Never commit personal/private mailbox addresses, inferred emails, invitation histories, subscriber records, consent evidence, access tokens, or API credentials.

## Current sources
- `connect-data/companies.json`: curated organisation candidates, official websites, categories and headquarters country.
- `connect-data/professionals.json`: existing manually curated, company-published business contact seed data. This is currently in a public repository and must be migrated to a secure backend before commercial launch; do not add new sensitive data here through automation.
- `connect-data/operator-ic-review-queue.json`: public professional discovery names, roles and source URLs (without guessed emails).
- `connect-data/email-discovery-sources.json`: allowlisted company-published pages approved for checking.
- `connect-data/email-discovery-report.json`: automated scan status, with no new email addresses.
- `connect.html`: company-first subscriber discovery and local-only meeting-preview frontend. No outbound invitations.

## Historical public technical presentation emails
A discovery pass confirmed four complete named operator work email records in two public technical presentations (PETRONAS, June 2014; PETRONAS Gas, November 2022). Those four were imported directly to the **isolated private MongoDB** `contacts` collection with source and date, each marked `published_historical_unconfirmed` and `contact_eligible=false`. They are *not* claimed to be currently deliverable, and no emails were sent.

The API-free `scripts/connect_document_email_discovery.py` supports curated historical PDF source rechecks, but the conference CDN's automated access/robots checks currently report **unavailable**. Its public report stores source statuses/counts only, never individual email values. It is not responsible for the four manually sourced private records. Adding more historical PDFs does not imply unlimited cross-web discovery.

The aggregate `connect-data/contact-metrics.json` presently reports 53 existing named email records plus four private historical entries (57 in all). It is a development snapshot, not a live MongoDB counting API. The new operator-published-emails.json file is separately committed and has its own live records, and aggregate counters are not automatically synchronized.

## GitHub publishing of public operator business email records (user-authorized)
`scripts/connect_operator_email_match.py` now writes complete, explicitly published operator technical **professional work** emails into `connect-data/operator-published-emails.json`. Each record includes name, operator, technical role, email address, exact source URL and uncertainty status. Existing entries are deduplicated by the professional ID and email. Emails on consumer/personal mailbox domains, masked or guessed addresses, generic shared inboxes, and ambiguous matches are not published. The GitHub Actions workflow commits this file after each relevant run. The static JSON is publicly readable because the repository is public.

The four previously researched historical PETRONAS/PETRONAS Gas presentation contacts were also explicitly added to this file, with source year and unverified historical status. No email is sent. Publication in GitHub is different from a permission to contact or a guarantee of deliverability.

## Operator engineer email evidence (development)
The five-minute workflow now runs `scripts/connect_operator_email_match.py` after personnel/source discovery. On robots-permitted operator pages it extracts complete addresses only when an explicit Schema.org Person entry or a self-contained staff card states the same person's name, technical I&C/metrology role, and employer. The name must match a known operator lead/candidate exactly. Generic department inboxes, masked addresses, ambiguous multi-address cards, and guessed company address patterns are rejected.

The public `connect-data/operator-email-evidence.json` contains only page-status and aggregate match counts, not extracted addresses. When a scoped `OILGAS_CONNECT_MONGODB_URI` runtime secret is available, source-backed email values can be upserted into the **private** `contacts` collection as `published_source_needs_review` and `contact_eligible=false`. Otherwise they are NOT retained across runs. **The secret and network path are not configured, so automatic persistence is currently inactive**. This cannot silently be called a working email database.

`scripts/test_connect_operator_email_match.py` validates identity binding, employer matching, masked-email rejection, generic inbox rejection, and ambiguous cards. No emails or calendar events are sent.

## Operator personnel extraction (source-grounded review stage)
`scripts/connect_operator_extraction.py` checks up to five recently discovered, robots-allowed operator pages per run. It extracts explicit schema.org `Person` entries, **plus short staff-card/list entries with an explicitly labelled name, technical role and operator affiliation**. Both forms require a technical I&C, metering or analyser job title and matching operator affiliation. Ambiguous free text, unrelated prose and generic job adverts do not qualify. No inference from generic page keywords, historical publications or employee directories is promoted to a confirmed employee.

Candidate records are saved to `connect-data/operator-person-candidates.json` with name, role, company, source URL and review status; **no email or phone fields**. The new `professional_candidates` collection in the isolated `oilandgas_connect` database is prepared to receive them via the optional MongoDB importer. Its credential-based scheduled writes are still disabled. Candidates are shown in the development Source Discoveries tab, not in meeting-ready contact results.

Zero candidates is a valid result when source pages don't explicitly name technical personnel. The system must not manufacture engineer identities or email addresses.

## API-free operator source discovery (active)
`scripts/connect_api_free_discovery.py` runs in the 5-minute GitHub Actions discovery workflow. It starts from the official websites of all operator-category companies in `connect-data/companies.json`, deduplicates hostnames, obeys publicly accessible robots.txt rules, follows relevant internal links (maximum depth 2), and fetches up to four pages per run. It never logs in, scrapes LinkedIn, calls a search API, generates email addresses, or sends emails/invitations.

`connect-data/api-free-discovery.json` persists the crawl queue and **unverified public source-page evidence**. `connect.html` reads this file automatically and offers a Source Discoveries view plus admin status. Sources are not verified personnel, and their snippets are scrubbed of email addresses and phone-like strings. A later, separate human-reviewed extraction step is needed before linking people or publishing contact details. The crawler cannot discover all websites on the internet: its reach is limited to discoverable links on seeded, permitted sites. GitHub schedule timing is best-effort.

The optional Brave Search integration has been removed from the scheduled workflow. It is not needed for Option A. The previous `web-discovery-index.json` is a legacy inactive artifact.

## Automated public-source evidence checking
The six-hourly scheduled `scripts/connect_email_discovery.py` workflow searches only explicitly approved publicly available company contact pages for exact person/name and address co-occurrence. It does not scrape LinkedIn, use enrichment marketplaces, guess addresses, send messages, or invoke calendar APIs. Results in the public report contain only lead IDs, source IDs and status; extracted email values are discarded because this repository is public.

**Limitation:** Until a private backend is connected, the workflow cannot permanently save newly discovered addresses or make them available to subscribers. The existing manually seeded email dataset is legacy data and should be migrated privately before expansion. `connect.html` automatically reads the newest committed JSON on page load (the HTML source does not need to be rewritten on every cycle). GitHub Actions, not a visitor's browser, performs the checks while the owner is offline. This is periodic rechecking of approved source URLs, **not** a general internet-wide discovery engine. New source URLs require review before being added.

## Private backend (required next)
Proposed collections:
1. companies: company_id, legal_name, aliases, category, headquarters, country operations, official_sources, updated_at.
2. professionals: professional_id, public_name, role, company_id, disciplines, location, external_source_refs, observed_at, last_verified_at, confidence, publication_status.
3. contacts: professional_id, channel, encrypted_address, origin, legal_basis, consent_or_legitimate_contact_review, last_verified_at, suppression_status.
4. subscriptions: member_id, status, payment_provider_reference, plan, entitlement, billing_dates.
5. meeting_requests: request_id, subscriber_id, professional_id, format, start_at_utc, time_zone, venue_or_online_link, purpose, provider_event_id, sent_at, status, response_history.
6. audit_events: actor, action, record_id, timestamp, source and change details.
7. suppression: recipient identifier (hashed where appropriate), opt-out channel and timestamp.

Never expose contacts or admin endpoints from a public GitHub Pages script.

## Product boundary
Oil & Gas Connect is for identifying company engineering personnel, vendor focal persons, technical decision-makers and arranging permitted meetings. It is not a publication or academic author discovery tool. Do not add publication-based discovery feeds to the subscriber interface.

## Ingestion pipeline
Discover permitted sources → extract work-related information → record source URL and date → normalize and match company → deduplicate → check publication/communications permissions → manual review when uncertain → publish eligible fields → periodic recheck → honour removals and opt-outs.

LinkedIn: discover profile links using permitted access, not unauthorized bulk scraping or email harvesting.

## Calendar delivery
No invitation should be sent without a subscriber click, an eligible contact route, validation of a proposed future date and meeting location/link, and clear organiser and attendee metadata. Subscriber is an attendee (and CC on the delivery email where supported). Verify actual calendar-event delivery and RSVP tracking with a provider; merely sending an email with an .ics attachment is not reliable RSVP synchronization.

## Release controls
- Development: publicly readable company catalog and *fictional* meeting previews.
- Prelaunch: private database, authentication, scoped API, rate limiting, audit logs, contact preferences, suppression and privacy notices.
- Launch: paid subscription verification and permitted live invitations.
