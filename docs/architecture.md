# Architecture and build discussion

**Audience:** engineers, reviewers, operators
**Last verified:** 2026-11-04

This page explains how the implemented system is put together: the runtime components, the request and pipeline flows, the data model, the safety mechanisms, and the trade-offs that shaped the code. It also records where the implementation diverges from the original design.

## 1. Problem and scope

Organizations publish APIs and web applications that change over time. Documentation drifts because updating it is manual. `docu` watches configured sources, detects changes, and asks an LLM to update only the documentation section affected by the change.

In scope:

- Multi-tenant organizations, membership roles, and email/password authentication.
- OpenAPI and web-page sources.
- Snapshot storage, structured and text diffs, triviality filtering.
- LLM section updates with a shared metered key.
- Automatic database publishing and an optional git/Cloudinary mirror.
- A REST API consumed by a frontend or automation.

Out of scope in the current repository:

- A frontend application.
- A deployable scheduler process.
- Container manifests.
- Human approval of generated content.
- Per-organization LLM keys.

## 2. Technology stack

| Layer | Choice | Notes |
|---|---|---|
| HTTP API | FastAPI | Sync and async endpoints, Pydantic v2 schemas |
| Server | Uvicorn | ASGI server |
| ORM | SQLAlchemy 2 async | `asyncpg` driver |
| Migrations | Alembic | Nine revisions in the current chain |
| Database | PostgreSQL 16/18 or Supabase | JSONB diff payloads, identity primary keys |
| Scheduling | APScheduler 3 | `AsyncIOScheduler` plus SQLAlchemy job store |
| Browser scraping | Playwright or Selenium | Chromium/Chrome, selected by `DOCVERSION_HEADLESS_BROWSER`, with HTTP fallback |
| Parsing | BeautifulSoup, PyYAML | HTML normalization and OpenAPI YAML |
| LLM | OpenAI Python SDK against NVIDIA NIM | JSON object response format |
| Password hashing | passlib, Argon2 | `argon2` scheme |
| Tokens | PyJWT HS256 | Access JWT plus opaque refresh tokens |
| Rate limiting | slowapi | In-process, per worker |
| Email | stdlib `smtplib` | Brevo-compatible relay |
| Blob storage | Local disk or Cloudinary | Private snapshot assets |
| Git mirror | `git` subprocess | Per-org checkout |
| Packaging | venv + `requirements.txt` | `pyproject.toml` also present |

Versions are constrained in `pyproject.toml`; `requirements.txt` has unpinned top-level names. The repository does not pin a lock for the pip path. For reproducible production builds, pin the resolved versions or use the existing `uv.lock` with a verified uv workflow.

## 3. Runtime topology

```mermaid
flowchart LR
    Client[API client or Swagger UI] -->|HTTPS| Nginx[Nginx TLS proxy]
    Nginx --> API[Uvicorn / FastAPI workers]
    API --> DB[(PostgreSQL / Supabase)]
    API -->|inline run-now| Pipeline[Pipeline code]
    Scheduler[APScheduler process<br/>not deployable yet] -.-> Pipeline
    Pipeline --> Adapters[OpenAPI / scrape adapters]
    Adapters --> Internet[Public source URLs]
    Pipeline --> Store[(Local disk or Cloudinary)]
    Pipeline --> LLM[NVIDIA NIM API]
    Pipeline --> DB
    Pipeline --> Git[Git export mirror]
```

Solid lines exist in the current code. The dotted scheduler path exists only as a class; no entrypoint starts it.

The API process and the pipeline share the same Python package. In the intended topology the scheduler would be a separate process; today `POST /run-now` executes the pipeline inside the API request.

## 4. Repository layout

```
app/
  adapters/     source-type fetch and normalization
  auth/         passwords, JWTs, refresh rotation, org access checks
  diff/         OpenAPI structured diff and text diff
  jobs/         retention cleanup
  llm/          NVIDIA client, encrypted key storage, metering, queue
  models/       SQLAlchemy models
  publish/      section replacement, database publish, git export
  routers/      auth, memberships, sources, docs
  scheduler/    APScheduler wrapper and pipeline orchestration
  scraper/      Playwright/Selenium/HTTP worker pool
  storage/      snapshot store protocol and backends
  config.py     pydantic-settings configuration
  db.py         engine, sessions, health probe
  csrf.py       signed double-submit middleware
  main.py       application factory and routes
  security.py   security headers, password hashing, SSRF validation
```

## 5. Application startup

`create_app()`:

1. Loads settings through `get_settings()`.
2. Runs `validate_settings()`. In production this refuses a default or short JWT secret, an explicitly non-secure cookie setting, and a Cloudinary backend without a URL.
3. Configures logging with a redaction filter.
4. Creates the FastAPI app and registers the slowapi limiter and error handler.
5. Adds middleware.
6. Registers a startup hook that creates the local snapshot directory (unless Cloudinary is selected) and the git export directory.
7. Includes the auth, memberships, sources, and docs routers.
8. Adds the root and health routes.

The database engine is created at import time in `app/db.py`. It does not connect until a request or startup task uses it.

### Middleware order

`add_middleware` wraps the application in reverse registration order. The effective order is:

```text
SecurityHeaders -> CORS -> CSRF -> router
```

Consequences:

- Security headers are applied even to CORS preflight and CSRF rejections.
- CORS headers are added to CSRF `403` responses.
- CSRF checks run before route dependencies and before the request body reaches a handler.
- `GET`, `HEAD`, and `OPTIONS` bypass CSRF. All `POST`, `PUT`, `PATCH`, and `DELETE` requests require a valid CSRF cookie and a matching `X-CSRF-Token` header.

## 6. Request lifecycle

1. Security headers are added to the response.
2. CORS decides whether the browser origin is allowed.
3. CSRF validates the signed cookie and header for unsafe methods.
4. FastAPI parses the body and validates the Pydantic schema. Invalid input returns `422`.
5. The route dependency reads the `access_token` cookie, decodes the JWT, validates issuer, audience, token type, and `ver` against `users.token_version`.
6. `get_current_org` resolves the path `org_id` and checks the caller's membership. A non-member receives `403`.
7. The handler applies a role check with `require_role`.
8. Queries include `org_id` explicitly. Cross-org object ids therefore resolve as `404` inside an org the caller can access, rather than leaking existence.
9. The session commits explicitly. There is no global transaction-per-request middleware.

Rate limiting is applied per route through slowapi decorators. The key is the client IP, except `run-now`, which is keyed by the path `org_id`. The limiter is in memory: multiple Uvicorn workers each maintain a separate counter.

## 7. Authentication model

- Registration lowercases the email, hashes the password with Argon2, creates a personal organization, and adds the user as `owner`.
- Email verification stores a SHA-256 hash of a random token with a 24-hour expiry. The raw token is only placed in the frontend URL, never in the API response.
- Login requires a verified, active user. It issues an HS256 access JWT (default 15 minutes) and an opaque refresh token (default 30 days).
- The access token is stored in an `HttpOnly` cookie at path `/`. The refresh token is `HttpOnly` at path `/auth`. The CSRF value is a JavaScript-readable cookie at `/`.
- Refresh tokens are stored hashed in `refresh_tokens` with a `family_id`. Rotation revokes the old row. Replaying a revoked token revokes the entire family and returns `401`.
- Password reset rotates the user's `token_version`, invalidating outstanding access JWTs, and deletes all refresh tokens.
- Logout revokes the presented refresh token and clears both auth cookies.

Cookie flags are derived from `environment` unless explicitly overridden:

| Environment | `Secure` | `SameSite` |
|---|---|---|
| `development` | false | `lax` |
| anything else | true | `none` |

`SameSite=None` requires `Secure`, so production must be served over HTTPS.

## 8. Tenancy and authorization

`organizations` is the tenant boundary. `org_memberships` joins users to organizations with one of four roles:

```text
owner (4) > admin (3) > member (2) > viewer (1)
```

The API uses the numeric hierarchy for `require_role`. A role can do anything a lower role can do.

| Action | Minimum role |
|---|---|
| List/get sources, runs, documents, history, diffs, members | viewer |
| Create/update sources; trigger a run | member |
| Delete a source; invite, change roles, remove members | admin |
| All owner-level behavior | owner |

Known authorization defects are documented in [Known limitations](known-limitations.md), including the ability of an admin to promote a member to owner.

## 9. Source adapters

All adapters return `AdapterResult(normalized, raw_bytes, excerpt, screenshot)`.

### OpenAPI adapter

- Validates the target URL with the SSRF guard.
- Fetches with `httpx`, following redirects, with a 30-second timeout.
- Parses JSON or YAML.
- Canonicalizes to compact JSON with sorted keys.
- Stores the canonical JSON as the normalized content and raw bytes.
- Does not retain the original formatting, so formatting-only changes do not create diffs.

### Scrape adapter

- Uses `ScraperWorkerPool`, which runs Playwright Chromium by default, can use Selenium Chrome via `DOCVERSION_HEADLESS_BROWSER=selenium`, and falls back to `httpx`.
- Crawls same-host links breadth-first, up to 25 pages per run.
- Validates every page URL before fetching.
- Removes `script`, `style`, `noscript`, `iframe`, `template`, `svg`, and `canvas`.
- Removes elements whose class names start with ad, analytics, banner, promo, cookie, tracking, or sponsored prefixes.
- Optionally scopes content to `css_scope_selector`.
- Removes `data-*`, `ng-*`, `aria-atomic`, and `aria-live` attributes.
- Normalizes ISO timestamps to `<timestamp>`.
- Captures a full-page screenshot of the first page when Playwright or Selenium is active.
- Joins multiple pages with `--- Page: <url> ---` headers.

### Webapp adapter

Fetches `/manifest.json`, fingerprints entry filenames, and falls back to the scrape adapter. The adapter is registered in code, but the public API only accepts `openapi` and `scrape`, so it cannot be selected through the API.

## 10. Pipeline

```mermaid
sequenceDiagram
    participant Caller
    participant API
    participant DB
    participant Adapter
    participant Store
    participant Diff
    participant LLM
    participant Publisher

    Caller->>API: POST /sources/{id}/run-now
    API->>DB: insert run_log (running)
    API->>Adapter: fetch(source)
    Adapter-->>API: normalized + raw + screenshot
    API->>DB: insert snapshot
    API->>Store: write raw/screenshot blob
    alt first run or forced initial doc
        API->>LLM: generate initial document
        LLM-->>API: full markdown + tokens
        API->>Publisher: set doc content, add DocUpdate(initial)
    else hash unchanged
        API-->>Caller: success_no_change
    else changed
        API->>Diff: compute(latest, new)
        Diff-->>API: payload + trivial flag
        alt trivial
            API-->>Caller: success_trivial
        else non-trivial
            API->>LLM: section update for diff
            LLM-->>API: section_key + new_content + tokens
            API->>Publisher: replace one section, add DocUpdate(published)
            API->>Publisher: optional git export + Cloudinary mirror
        end
    end
    API->>DB: update run_log outcome
    API-->>Caller: 202 enqueued
```

Key behavior:

- The run-now route awaits the entire pipeline. The `202` status describes the intended queue semantics, not the current execution model.
- A per-source `asyncio.Lock` lives in a process-local dictionary. It prevents overlapping runs within one process only.
- If a lock is already held, a `skipped` run log is written.
- Exceptions are caught in `trigger_pipeline_run`, the run is marked `failed`, and the API still returns `202`. There is no error field in the run-now response.
- Snapshot rows and blobs are persisted before diffing and before the LLM call. A failed run can therefore leave a snapshot that becomes the "latest" baseline for the next comparison.
- The LLM queue is a module-level singleton per process. It serializes calls (`max_concurrency=1`), throttles to 10 calls per minute, and retries transient failures once with exponential backoff.
- `DOCVERSION_LLM_RATE_PER_MINUTE` is defined but not passed to the queue.
- If no LLM key is available, the pipeline returns `success_skipped`; an initial document may remain empty.
- Initial generation receives only the 2,048-character `normalized_excerpt`, not the full normalized source.
- If the organization is over quota, a `rejected` `DocUpdate` is recorded and no document content is changed.

## 11. Diff engines

### OpenAPI

`OpenAPIDiffEngine` parses both canonical JSON snapshots and recursively compares objects and arrays. It emits:

```json
{
  "format": "oasdiff",
  "change_count": 3,
  "changes": [
    {"type": "added", "path": "/paths/~1pets", "value": "..."},
    {"type": "removed", "path": "/info/version", "value": "..."},
    {"type": "changed", "path": "/info/title", "old_value": "...", "new_value": "..."}
  ]
}
```

Values are truncated at 2,000 characters. The format name is `oasdiff` for compatibility with the design vocabulary, but the implementation is a Python recursive walker, not the `oasdiff` binary.

OpenAPI changes are never marked trivial.

### Text

`TextDiffEngine` decodes both snapshots and produces a unified diff. Its payload includes `format: "unified"`, `lines`, and `change_ratio`. A diff is trivial when:

- The change ratio is below `0.02`, or
- The only differences are whitespace.

The scraper additionally normalizes ISO timestamps before hashing.

## 12. Publishing

The database is authoritative.

- `docs.current_content_md` is the materialized current document.
- `docs.version` increments on each publish.
- `doc_updates` is the append-only audit trail with status `initial`, `published`, or `rejected`.
- `publish_to_db` is idempotent per diff for published updates.
- `apply_section_update` replaces only the matching heading body. It refuses model output containing three or more `##` headings to prevent whole-document replacement.
- Missing sections are appended.
- If `git_export_enabled` is true, the document is written to `<git_export_base_dir>/<org_slug>/<doc_slug>.md`, committed, and optionally pushed.
- Git failures are logged and do not roll back the database publish.
- If a Cloudinary URL is configured, the exported markdown is also uploaded as a public raw asset under `git-exports/<org_slug>/<doc_slug>.md`.

There is no API to enable git export, set its remote, or configure a custom domain. Those fields are currently managed directly in the database.

## 13. Storage

`SnapshotStore` defines `write_raw`, `read_raw`, `delete_raw`, and `list_refs`.

- `local`: writes `<snapshot_id>.raw` and `<snapshot_id>.png` under `DOCVERSION_SNAPSHOT_STORAGE_DIR`. References are absolute paths.
- `cloudinary`: writes private assets under `snapshots/<id>.raw` and `snapshots/<id>.png`. References are public IDs, not URLs. Reads use signed private-download URLs.
- Deleting a source best-effort deletes every referenced blob before deleting rows.
- Retention deletes blobs, then snapshots older than 90 days, then diffs older than 90 days, and finally orphaned blobs.

Local storage is the default. Production with `storage_backend=cloudinary` is validated to require `DOCVERSION_CLOUDINARY_URL`.

## 14. Security design

- Passwords: Argon2 via passlib.
- Tokens: HS256 with issuer and audience validation; `ver` claim tied to `users.token_version`.
- Cookies: `HttpOnly`, environment-derived `Secure`/`SameSite`.
- CSRF: signed double-submit on all unsafe methods.
- Rate limiting: login, password reset, run-now, public documents.
- CORS: explicit allow-list with credentials enabled.
- Security headers: `nosniff`, `DENY` framing, `no-referrer`, HSTS outside development, no-store on auth paths.
- Logging: regex redaction of `nvapi-` keys, bearer tokens, and password-like values.
- SSRF: block loopback, private, link-local, reserved, and multicast ranges; resolve hostnames and reject blocked results; revalidate discovered crawl links.
- LLM input: both document and diff are labeled untrusted data in the system prompt; the model is told to report injection attempts.
- Section writes: model output is constrained to one section and rejected if it looks like a full document.

These controls have known gaps. In particular, redirects are not revalidated after the initial URL check, DNS can change between validation and fetch, and the scheduler/zoning defects affect correctness rather than confidentiality. See [Known limitations](known-limitations.md) and the [Security checklist](operations/security-checklist.md).

## 15. Divergences from `design_spec.md`

| Design says | Implementation today |
|---|---|
| Scheduler runs the pipeline in a separate process | No scheduler entrypoint; run-now executes inline |
| API handlers never run scraping or Playwright | Run-now does exactly that |
| `oasdiff` binary/structured changelog | Python recursive JSON diff labeled `oasdiff` |
| Custom domains and git export configurable in the product | Database-only fields; no API |
| React frontend | Not present |
| Per-org settings endpoint | Not present |
| Shared app URL for docs | Only custom-domain public route exists |
| Source types include `webapp` | Adapter exists; API accepts only `openapi` and `scrape` |
| `sources.doc_target_id` links a source to a doc | Column removed; doc lookup is by `source_id` |
| Indexes on docs `(org_id, updated_at)` | Dropped by migration `dda4699585d1` and not restored |
| Snapshot/diff indexes descending | Migration `dda4699585d1` recreated ascending |

## 16. Extension points

- **New source type:** implement the adapter protocol, register it in `get_adapter`, and extend the `SourceCreate` literal if it should be API-selectable.
- **New diff engine:** return a `DiffResult` and register it in `get_diff_engine`.
- **New snapshot backend:** implement `SnapshotStore` and extend `get_snapshot_store`.
- **New publish target:** call it after the database publish and treat failures as non-authoritative.
- **Scheduler process:** add a console entrypoint or `__main__` module that constructs `DocVersionScheduler` with a real session factory, starts it, syncs jobs, and shuts down cleanly.

See [Extending](development/extending.md) for implementation notes.
