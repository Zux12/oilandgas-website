# Oil & Gas Connect — Data Architecture (v0.6)

## Scope
This repository is publicly readable. Only company information and explicitly approved public directory profiles may appear here. Do not commit personal email addresses, invitation histories, subscriber records, consent evidence, access tokens, or API credentials.

## Current sources
- `connect-data/companies.json`: curated organisation candidates, official websites, categories and headquarters country.
- `connect-data/professionals.json`: existing manually curated, company-published business contact seed data. This is currently in a public repository and must be migrated to a secure backend before commercial launch; do not add new sensitive data here through automation.
- `connect-data/operator-ic-review-queue.json`: public professional discovery names, roles and source URLs (without guessed emails).
- `connect-data/email-discovery-sources.json`: allowlisted company-published pages approved for checking.
- `connect-data/email-discovery-report.json`: automated scan status, with no new email addresses.
- `connect.html`: company-first subscriber discovery and local-only meeting-preview frontend. No outbound invitations.

## Broad search-index discovery
`scripts/connect_web_discovery.py` is launched by the existing five-minute GitHub Actions schedule. It calls the documented Brave Web Search API only when the repository secret `BRAVE_SEARCH_API_KEY` is configured. It rotates combinations of operator names and I&C disciplines, with a 36-query-per-day cap to control costs and API usage. The output file `connect-data/web-discovery-index.json` contains *search evidence candidates*, not verified professional identities, email addresses, or meeting eligibility. Search snippets have email addresses removed, and URLs are de-tracked. Source results require review before becoming subscriber contacts. Without the API key, the process records `requires_api_key` and does not claim to search the internet.

The API secret must remain in GitHub Actions secrets, never in HTML or committed files. This process never sends outbound emails or calendar invites.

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
