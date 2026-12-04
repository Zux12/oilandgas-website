# Oil & Gas Connect — Data Architecture (v0.4)

## Scope
This repository is publicly readable. Only company information and explicitly approved public directory profiles may appear here. Do not commit personal email addresses, invitation histories, subscriber records, consent evidence, access tokens, or API credentials.

## Current sources
- `connect-data/companies.json`: curated organisation candidates, official websites, categories and headquarters country.
- `connect-data/professionals.json`: **empty until a secured review and publication process exists**. Never automatically fill from scraped profile sites.
- `connect.html`: company-first subscriber search and local invitation-preview frontend. No individual engineer results are claimed until verified professional records are available.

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
