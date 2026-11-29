# Configuration

**Audience:** operators and developers
**Last verified:** 2026-11-04

`docu` is configured entirely through `DOCVERSION_*` environment variables and an env file. There is no settings API and no database-backed configuration.

For the full variable table, see [Environment variables](reference/environment-variables.md).

## 1. How settings load

At startup, `app.config.get_settings()`:

1. Reads `DOCVERSION_ENV_FILE` from the process environment.
2. Falls back to `.env` in the current working directory.
3. Loads that file with pydantic-settings.
4. Applies process environment values over file values.
5. Caches the result for the process lifetime.

Changing the env file requires a restart. `DOCVERSION_ENV_FILE` itself cannot be set inside the env file, because the loader needs it before reading the file.

```bash
export DOCVERSION_ENV_FILE=/etc/docversion/.env
uvicorn app.main:app
```

The `alembic` CLI, the backup scripts, and the heartbeat script all read the same variable. Export it in every shell that runs them.

## 2. Minimal development configuration

```dotenv
DOCVERSION_ENVIRONMENT=development
DOCVERSION_DATABASE_URL=postgresql+asyncpg://docversion:docversion@localhost:5432/docversion
DOCVERSION_JWT_SECRET_KEY=dev-only-change-me
DOCVERSION_SNAPSHOT_STORAGE_DIR=./snapshots
DOCVERSION_GIT_EXPORT_BASE_DIR=./git-exports
```

Development defaults are permissive: SQL echo only if `DOCVERSION_DEBUG=true`, cookies without `Secure`, `SameSite=Lax`, built-in localhost CORS origins, and no production guard.

## 3. Production guard

`validate_settings()` runs before the app is created. When `DOCVERSION_ENVIRONMENT` is exactly `production`, it refuses to start if:

- `DOCVERSION_JWT_SECRET_KEY` is the built-in development value or shorter than 32 characters.
- `DOCVERSION_COOKIE_SECURE` is explicitly `false`.
- `DOCVERSION_STORAGE_BACKEND=cloudinary` without `DOCVERSION_CLOUDINARY_URL`.

The guard does **not** reject:

- An empty SMTP host. Email flows then silently skip delivery.
- An empty NVIDIA key. Runs end as `success_skipped`.
- A missing or non-HTTPS frontend URL.
- `SameSite=None` without a validating browser. You are responsible for serving over HTTPS.
- Weak CORS or missing custom-domain configuration.

Use the [Security checklist](operations/security-checklist.md) in addition to the guard.

## 4. Database URL and SSL

The application uses SQLAlchemy async with `asyncpg`. Alembic and the scripts convert the driver to psycopg2 or plain `postgresql://`.

```dotenv
DOCVERSION_DATABASE_URL=postgresql+asyncpg://user:password@host:5432/dbname
DOCVERSION_DATABASE_SSLMODE=require
```

- URL-encode `@`, `:`, `/`, and `#` in passwords.
- For Supabase, prefer the **session pooler** on port `5432` for the API, because asyncpg uses prepared statements that are unsafe with the transaction pooler on `6543`. If you must use `6543`, expect prepared-statement errors and test migrations carefully.
- Set `DOCVERSION_DATABASE_SSLMODE=require` for Supabase. The setting is appended to both async and sync URLs.
- Alembic uses the same URL, with `+asyncpg` normalized to `+psycopg2` for the sync engine.

Connection pool defaults are 5 connections plus 10 overflow. Supabase pooler limits are per project; lower them for small instances.

## 5. Secrets

Generate independent values:

```bash
openssl rand -hex 32                    # JWT secret
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

### JWT secret

`DOCVERSION_JWT_SECRET_KEY` signs access tokens and the CSRF MAC. Rotating it invalidates all access tokens and all outstanding CSRF cookies, but does **not** revoke refresh tokens. To force a full re-login, also rotate `users.token_version` for all users or clear `refresh_tokens`.

### NVIDIA key

Two forms are supported:

- `DOCVERSION_NVIDIA_API_KEY` - plaintext, simplest, visible in the process environment.
- `DOCVERSION_NVIDIA_API_KEY_ENCRYPTED` - Fernet ciphertext, decrypted with `DOCVERSION_FERNET_MASTER_KEY`.

Encrypt a key once:

```bash
read -rsp "NVIDIA API key: " NVIDIA_KEY; echo
python - <<'PY'
import os
from cryptography.fernet import Fernet

fernet = Fernet(os.environ["DOCVERSION_FERNET_MASTER_KEY"].encode())
print(fernet.encrypt(os.environ["NVIDIA_KEY"].encode()).decode())
PY
```

Put the printed value in `DOCVERSION_NVIDIA_API_KEY_ENCRYPTED`. The master key must remain available for the process; losing it makes the ciphertext unrecoverable. Rotating the master key requires re-encrypting the API key.

The encrypted form is preferred because it keeps the raw NVIDIA key out of `/proc/<pid>/environ` and crash dumps. It does not protect against an attacker who can read both the env file and the process memory.

### SMTP

`DOCVERSION_SMTP_HOST` empty disables sending. With a host, the client uses `starttls()` and optional username/password authentication. A relay that requires implicit TLS on port 465 will not work without a code change; port 587 with STARTTLS is the supported path.

## 6. Cookies, CSRF, and CORS

These settings interact. A misconfiguration usually appears as a login that succeeds but a session that immediately fails.

| Setting | Effect |
|---|---|
| `DOCVERSION_COOKIE_SECURE` | `Secure` flag on access, refresh, and CSRF cookies |
| `DOCVERSION_COOKIE_SAMESITE` | `SameSite` for all three cookies |
| `DOCVERSION_CORS_ORIGINS` | Browser origins allowed to send credentialed requests |
| `DOCVERSION_FRONTEND_URL` | Target of links in verification and reset emails only; not a CORS setting |

Unset cookie values derive from `DOCVERSION_ENVIRONMENT`:

```text
development -> Secure=false, SameSite=lax
other       -> Secure=true,  SameSite=none
```

For a cross-site frontend over HTTPS, keep the production defaults and set CORS to the exact frontend origin:

```dotenv
DOCVERSION_ENVIRONMENT=production
DOCVERSION_CORS_ORIGINS=https://admin.example.com
```

Rules:

- Do not use `*` in `DOCVERSION_CORS_ORIGINS`; credentials and wildcards are incompatible.
- Include scheme and port exactly. No trailing slash.
- `SameSite=None` requires `Secure`, which requires HTTPS.
- The frontend must call `GET /auth/csrf` first and echo the `csrf_token` cookie in `X-CSRF-Token` on every `POST`, `PUT`, `PATCH`, and `DELETE`.
- The CSRF cookie is deliberately not `HttpOnly`; JavaScript must read it.

## 7. Storage

### Local disk

```dotenv
DOCVERSION_STORAGE_BACKEND=local
DOCVERSION_SNAPSHOT_STORAGE_DIR=/var/lib/docversion/snapshots
```

Snapshot references in the database are absolute filesystem paths. Moving the service to another host requires copying the directory to the same path, or updating the references.

### Cloudinary

```dotenv
DOCVERSION_STORAGE_BACKEND=cloudinary
DOCVERSION_CLOUDINARY_URL=cloudinary://<api_key>:<api_secret>@<cloud_name>
```

Raw snapshots and screenshots are uploaded as private assets. The database stores Cloudinary public IDs, not URLs. Reads use signed private-download URLs.

Do not switch backends without migrating existing blobs; old references will not resolve.

### Git export

`DOCVERSION_GIT_EXPORT_BASE_DIR` is created at startup. Export is controlled per document by `docs.git_export_enabled`, which has no API. Enabling it also requires a per-organization `git_repo_url` and credentials in the environment of the process running git. Without them, publication succeeds but the export fails and logs an error.

## 8. LLM behavior settings

| Variable | Effect |
|---|---|
| `DOCVERSION_NVIDIA_BASE_URL` | OpenAI-compatible base URL |
| `DOCVERSION_NVIDIA_MODEL` | Model name sent in each request |
| `DOCVERSION_LLM_CALL_TIMEOUT_SECONDS` | Per-call HTTP timeout |
| `DOCVERSION_LLM_RATE_PER_MINUTE` | **Ignored.** The queue is fixed at 10 calls/minute |
| `DOCVERSION_SCRAPE_TIMEOUT_SECONDS` | **Ignored.** Adapters use their own 30-second timeouts |

The queue is process-local with concurrency 1. Running multiple API workers multiplies both concurrency and rate limits.

## 9. Browser scraping

`DOCVERSION_HEADLESS_BROWSER` selects the headless engine for `scrape` sources:

| Value | Behavior |
|---|---|
| `playwright` (default) | Chromium via Playwright; full-page screenshots |
| `selenium` | Headless Chrome via Selenium; full-page screenshots via CDP |

Both engines crawl internal links, honor `css_scope_selector`, and fall back to `httpx` if the browser engine cannot start or raises. Selenium requires Chrome and a matching driver; Selenium Manager resolves the driver automatically. Unknown values fall back to Playwright.

## 10. Logging and debug

- `DOCVERSION_LOG_LEVEL` sets the root logger level.
- `DOCVERSION_DEBUG=true` enables SQLAlchemy SQL echo and includes exception detail in 500 responses. Do not enable it in production: SQL echo can include parameter values.
- A logging filter redacts `nvapi-*` keys, `Bearer` tokens, and password-like fields. It is a pattern filter, not a guarantee. Avoid logging request bodies or database URLs.

## 11. Changing configuration safely

1. Edit the env file as the deployment user.
2. Validate that the service still starts in a staging environment.
3. Restart the API process.
4. Confirm `GET /` responds and a known authenticated endpoint works.
5. Check logs for startup validation errors.
6. Re-run the [Security checklist](operations/security-checklist.md) for security-relevant changes.

For database or storage changes, follow [Upgrades and rollback](operations/upgrades-and-rollback.md).
