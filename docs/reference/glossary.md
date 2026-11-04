# Glossary

**Audience:** everyone
**Last verified:** 2026-11-04

| Term | Meaning |
|---|---|
| **Access token** | Short-lived HS256 JWT in the `access_token` cookie, used to authenticate API requests |
| **Adapter** | Code that fetches and normalizes one source type (`openapi`, `scrape`, or the unexposed `webapp`) |
| **Admin** | Organization role that can manage members and delete sources. Current code also lets admins promote to owner and modify owners; this is a defect |
| **Audit trail** | Append-only `doc_updates` rows recording every initial, published, or rejected document change |
| **Cloudinary backend** | Snapshot storage mode that uploads private raw files and screenshots to Cloudinary |
| **CSRF** | Cross-site request forgery. This API uses a signed double-submit cookie and `X-CSRF-Token` |
| **Custom domain** | A verified organization domain that resolves public documents via the `Host` header |
| **Diff** | A row in `diffs` containing an OpenAPI change list or a unified text diff |
| **Doc** | A generated markdown document, one per source in practice, owned by an organization |
| **Doc update** | One audit row for a document change, including rejected and initial entries |
| **Fernet** | Symmetric encryption used to protect the NVIDIA API key at rest |
| **Git export** | Optional mirroring of a document to a git checkout; enabled per document in the database |
| **Inline run** | The current behavior where `run-now` executes the entire pipeline inside the HTTP request |
| **JWT** | JSON Web Token used for the access token |
| **LLM queue** | Process-local queue that serializes and throttles NVIDIA calls |
| **Member** | Organization role that can create and update sources and trigger runs |
| **Membership** | The `org_memberships` join row between a user and an organization, carrying a role |
| **NIM** | NVIDIA Inference Microservices, the OpenAI-compatible LLM endpoint used here |
| **Normalized content** | Canonical representation used for hashing and diffing (compact JSON for OpenAPI, cleaned text for scrape) |
| **OpenAPI source** | A source whose target is a JSON or YAML OpenAPI document |
| **Org** | Organization, the tenant boundary for sources, documents, members, and usage |
| **Owner** | Highest organization role. No endpoint currently requires owner specifically; admin is sufficient for ownership changes |
| **Pipeline** | Fetch, snapshot, hash, diff, LLM update, publish, and export |
| **Public document** | A document served without authentication at `GET /docs/{slug}` when the `Host` is a verified custom domain |
| **Refresh token** | Opaque long-lived token in the `refresh_token` cookie, rotated on every refresh |
| **Refresh family** | All rotations of one login, tracked by `family_id`; replay revokes the family |
| **Retention job** | Code that deletes snapshots, diffs, and blobs older than 90 days; currently unscheduled |
| **Run** | One pipeline execution, recorded in `run_logs` |
| **Scrape source** | A source that crawls and normalizes web pages |
| **Section key** | The markdown heading identifying the part of a document the LLM may replace |
| **Snapshot** | One fetched version of a source, with a content hash and stored raw blob |
| **SSRF** | Server-side request forgery. The API blocks private and reserved targets |
| **Token quota** | Per-organization LLM token allowance; `0` means unlimited |
| **Trivial change** | A diff below the 2% threshold or whitespace-only, which skips the LLM |
| **Viewer** | Lowest organization role; read-only access to sources, runs, documents, and members |
| **Webapp adapter** | Adapter that fingerprints a web app manifest and falls back to scraping; not API-selectable |
