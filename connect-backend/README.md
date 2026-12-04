# Oil & Gas Connect private API (development)

This directory is the **backend source code only**. It is not deployed by GitHub Pages.

- `npm install`, then `MONGODB_URI=... CONNECT_ALLOWED_ORIGIN=https://oilandgas.eu.com npm start` in a private server runtime.
- Requires **only** the `oilandgas_connect` database; create a dedicated MongoDB database user with `read` on that database for this API.
- The MongoDB connection string must be an environment secret, never placed in public GitHub or HTML.
- Only public professional name, company, role, market, discipline and status metadata are returned. Individual emails, phone numbers, raw source URLs and private contact records are never returned.
- A production rollout must have subscriber authentication, rate limits, monitoring, and a secured administrative data-access service. **Do not point a publicly available website at an unrestricted contact endpoint.**
- No endpoints to send email, calendar invitations or messages exist.
- The deployment needs a valid domain, HTTPS and MongoDB network allowlisting. No existing paid Railway or other services were used.

## Current deployment readiness (5 December 2026)
- MongoDB Atlas M0 cluster `OilandgasConnectFree` exists in isolated Project 0.
- `oilandgas_connect` has seed data, imported through the connected Atlas administration tool.
- Project 0 currently has **no Atlas database users** and **no network access-list entries** for external runtimes.
- The API is **not deployed**, and `connect-data/runtime-config.json` leaves `api_base_url` blank, so visitors continue to use the static directory.
- The GitHub Actions sync runs a dry-run by default. Set `MONGO_SYNC_ENABLED=true` repository variable only after creating a dedicated readWrite role restricted to `oilandgas_connect`, placing its connection string in the `OILGAS_CONNECT_MONGODB_URI` Actions secret, and establishing secure network connectivity.
- Do not open Atlas to `0.0.0.0/0` just to enable GitHub-hosted automation. Prefer stable, narrowly allowlisted egress/private access and a compatible free hosting method.
- The backend needs an independent, secret-backed **read-only** Atlas user. Do not reuse the sync writer.
- For the commercial paid subscription: require authenticated subscribers and rate limiting before exposing the service. The read-only API is currently a **development scaffold**, not a protected customer endpoint.
- The discovery workflow (public company pages and optional search API) remains separate and continues without sending messages.
