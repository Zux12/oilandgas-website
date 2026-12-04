# Oil & Gas Connect private API (development)

This directory is the **backend source code only**. It is not deployed by GitHub Pages.

- `npm install`, then `MONGODB_URI=... CONNECT_ALLOWED_ORIGIN=https://oilandgas.eu.com npm start` in a private server runtime.
- Requires **only** the `oilandgas_connect` database; create a dedicated MongoDB database user with `read` on that database for this API.
- The MongoDB connection string must be an environment secret, never placed in public GitHub or HTML.
- Only public professional name, company, role, market, discipline and status metadata are returned. Individual emails, phone numbers, raw source URLs and private contact records are never returned.
- A production rollout must have subscriber authentication, rate limits, monitoring, and a secured administrative data-access service. **Do not point a publicly available website at an unrestricted contact endpoint.**
- No endpoints to send email, calendar invitations or messages exist.
- The deployment needs a valid domain, HTTPS and MongoDB network allowlisting. No existing paid Railway or other services were used.
