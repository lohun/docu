# Environment variables

**Audience:** operators and developers
**Last verified:** 2026-11-04

All application settings use the `DOCVERSION_` prefix. Values in the process environment take precedence over the env file. Unless noted, an empty string means "unset".

The application reads the env file named by the `DOCVERSION_ENV_FILE` environment variable, falling back to `.env` in the working directory. `DOCVERSION_ENV_FILE` must be in the process environment; putting it inside the env file does not redirect loading.

## Core

| Variable | Default | Required in production | Consumed by | Notes |
|---|---|---|---|---|
| `DOCVERSION_APP_NAME` | `docversion` | no | FastAPI title, `GET /` | Cosmetic |
| `DOCVERSION_ENVIRONMENT` | `development` | yes | Validation, cookies, HSTS | `production` enables fail-fast checks; `development` relaxes cookie flags |
| `DOCVERSION_DEBUG` | `false` | no | SQL echo, 500 detail | Never enable in production |
| `DOCVERSION_LOG_LEVEL` | `INFO` | no | Root logger | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` |
| `DOCVERSION_ENV_FILE` | `.env` | no | Settings loader, scripts | Must be exported in the process environment |

## Database

| Variable | Default | Required in production | Notes |
|---|---|---|---|
| `DOCVERSION_DATABASE_URL` | `postgresql+asyncpg://docversion:docversion@localhost:5432/docversion` | yes | asyncpg URL. URL-encode special characters in the password |
| `DOCVERSION_DATABASE_SSLMODE` | empty | yes (`require` for Supabase) | Appended to the URL for both asyncpg and psycopg2 |
| `DOCVERSION_DATABASE_POOL_SIZE` | `5` | no | SQLAlchemy pool size |
| `DOCVERSION_DATABASE_MAX_OVERFLOW` | `10` | no | SQLAlchemy overflow |
| `DOCVERSION_DATABASE_CONNECT_TIMEOUT_SECONDS` | `10` | no | asyncpg connect timeout |

The same effective URL is used by Alembic, the API engine, and the backup/heartbeat scripts after driver substitution. Scripts convert `postgresql+asyncpg://` and `postgresql+psycopg2://` to `postgresql://` before invoking `pg_dump` or `psql`.

## Authentication and cookies

| Variable | Default | Required in production | Notes |
|---|---|---|---|
| `DOCVERSION_JWT_SECRET_KEY` | `dev-only-insecure-secret-change-me` | yes, at least 32 characters and not the default | Signs access JWTs and the CSRF MAC |
| `DOCVERSION_JWT_ISSUER` | `docversion-api` | no | Validated on decode |
| `DOCVERSION_JWT_AUDIENCE` | `docversion-app` | no | Validated on decode |
| `DOCVERSION_ACCESS_TOKEN_EXPIRE_MINUTES` | `15` | no | Access JWT lifetime |
| `DOCVERSION_REFRESH_TOKEN_EXPIRE_DAYS` | `30` | no | Refresh token and CSRF cookie lifetime |
| `DOCVERSION_COOKIE_SECURE` | unset | must not be `false` | Unset derives from environment |
| `DOCVERSION_COOKIE_SAMESITE` | unset | no | Unset derives from environment |
| `DOCVERSION_CORS_ORIGINS` | empty | recommended | Comma-separated exact origins. Empty uses built-in defaults |

Cookie derivation when `DOCVERSION_COOKIE_SECURE` and `DOCVERSION_COOKIE_SAMESITE` are unset:

| `DOCVERSION_ENVIRONMENT` | Secure | SameSite |
|---|---|---|
| `development` | false | `lax` |
| any other value | true | `none` |

Production validation rejects an explicitly false `DOCVERSION_COOKIE_SECURE`.

Built-in CORS defaults when `DOCVERSION_CORS_ORIGINS` is empty:

```text
http://localhost:8080
http://localhost:5173
https://api-monitor-hub.vercel.app
```

Setting the variable replaces the list; it does not append.

## Email

| Variable | Default | Required in production | Notes |
|---|---|---|---|
| `DOCVERSION_SMTP_HOST` | empty | for email flows | Empty disables outbound email and logs a skip |
| `DOCVERSION_SMTP_PORT` | `587` | no | `smtplib` with `starttls()` |
| `DOCVERSION_SMTP_USERNAME` | empty | for authenticated relays | |
| `DOCVERSION_SMTP_PASSWORD` | empty | for authenticated relays | |
| `DOCVERSION_MAIL_FROM` | `noreply@example.com` | yes | Envelope `From` header |
| `DOCVERSION_FRONTEND_URL` | `http://localhost:5173` | yes | Prefix for verification and reset links |

Email links point to:

```text
<frontend_url>/verify-email?token=<token>
<frontend_url>/reset-password?token=<token>
```

The backend does not serve those pages.

## Storage and paths

| Variable | Default | Required in production | Notes |
|---|---|---|---|
| `DOCVERSION_SNAPSHOT_STORAGE_DIR` | `./snapshots` | for `local` | Created on startup; absolute path recommended |
| `DOCVERSION_GIT_EXPORT_BASE_DIR` | `./git-exports` | for git export | Created on startup |
| `DOCVERSION_STORAGE_BACKEND` | `local` | yes | `local` or `cloudinary` |
| `DOCVERSION_CLOUDINARY_URL` | empty | when backend is `cloudinary` | `cloudinary://<api_key>:<api_secret>@<cloud_name>` |

Production validation rejects `storage_backend=cloudinary` without `DOCVERSION_CLOUDINARY_URL`.

## Scraping

| Variable | Default | Required in production | Notes |
|---|---|---|---|
| `DOCVERSION_HEADLESS_BROWSER` | `playwright` | no | Browser engine for `scrape` sources: `playwright` or `selenium`. Selenium uses headless Chrome and captures full-page screenshots via CDP. Both engines fall back to `httpx` when the browser is unavailable. |
| `DOCVERSION_SCRAPE_TIMEOUT_SECONDS` | `30` | no | **Defined but not wired.** The scraper uses a hardcoded 30-second timeout |

## LLM

| Variable | Default | Required in production | Notes |
|---|---|---|---|
| `DOCVERSION_FERNET_MASTER_KEY` | empty | when using an encrypted key | Fernet key used to decrypt `DOCVERSION_NVIDIA_API_KEY_ENCRYPTED` |
| `DOCVERSION_NVIDIA_API_KEY` | empty | one of the two key forms | Plaintext platform key; avoid in production |
| `DOCVERSION_NVIDIA_API_KEY_ENCRYPTED` | empty | preferred | Fernet ciphertext containing the NVIDIA key |
| `DOCVERSION_NVIDIA_BASE_URL` | `https://integrate.api.nvidia.com/v1` | no | OpenAI-compatible endpoint |
| `DOCVERSION_NVIDIA_MODEL` | `meta/llama-3.3-70b-instruct` | no | Model identifier |
| `DOCVERSION_LLM_CALL_TIMEOUT_SECONDS` | `300` | no | OpenAI SDK timeout. `.env.example` sets `60` |
| `DOCVERSION_LLM_RATE_PER_MINUTE` | `10` | no | **Defined but not wired.** The queue always uses 10 |

If both key forms are set, the encrypted value is tried first. A decryption failure raises `KeyStoreError` and aborts the run.

## Test-only

| Variable | Default | Notes |
|---|---|---|
| `DOCVERSION_TEST_DATABASE_URL` | unset | Read by `conftest.py`, not by the application. The test suite migrates it and truncates its application tables after each test. Never point it at production |

## Duplicate fields in the settings class

`app/config.py` also defines uppercase fields such as `DOCVERSION_APP_NAME`, `DOCVERSION_ENVIRONMENT`, and `NVIDIA_API_KEY`. Because the settings model already uses `env_prefix="DOCVERSION_"`, these are not independent aliases for the documented variables. They are implementation residue. Use only the names in the tables above.

## Example production file

```dotenv
DOCVERSION_ENVIRONMENT=production
DOCVERSION_DEBUG=false
DOCVERSION_LOG_LEVEL=INFO

DOCVERSION_DATABASE_URL=postgresql+asyncpg://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres
DOCVERSION_DATABASE_SSLMODE=require
DOCVERSION_DATABASE_POOL_SIZE=5
DOCVERSION_DATABASE_MAX_OVERFLOW=10

DOCVERSION_JWT_SECRET_KEY=<at-least-32-random-characters>
DOCVERSION_JWT_ISSUER=docversion-api
DOCVERSION_JWT_AUDIENCE=docversion-app
DOCVERSION_ACCESS_TOKEN_EXPIRE_MINUTES=15
DOCVERSION_REFRESH_TOKEN_EXPIRE_DAYS=30
DOCVERSION_COOKIE_SECURE=true
DOCVERSION_COOKIE_SAMESITE=none
DOCVERSION_CORS_ORIGINS=https://admin.example.com

DOCVERSION_SMTP_HOST=smtp-relay.brevo.com
DOCVERSION_SMTP_PORT=587
DOCVERSION_SMTP_USERNAME=<smtp-user>
DOCVERSION_SMTP_PASSWORD=<smtp-password>
DOCVERSION_MAIL_FROM=noreply@example.com
DOCVERSION_FRONTEND_URL=https://admin.example.com

DOCVERSION_SNAPSHOT_STORAGE_DIR=/var/lib/docversion/snapshots
DOCVERSION_GIT_EXPORT_BASE_DIR=/var/lib/docversion/git-exports
DOCVERSION_STORAGE_BACKEND=cloudinary
DOCVERSION_CLOUDINARY_URL=cloudinary://<key>:<secret>@<cloud>

DOCVERSION_FERNET_MASTER_KEY=<fernet-key>
DOCVERSION_NVIDIA_API_KEY_ENCRYPTED=<ciphertext>
DOCVERSION_NVIDIA_BASE_URL=https://integrate.api.nvidia.com/v1
DOCVERSION_NVIDIA_MODEL=meta/llama-3.3-70b-instruct
DOCVERSION_LLM_CALL_TIMEOUT_SECONDS=60
```

Generate secrets with commands such as:

```bash
openssl rand -hex 32
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Do not commit the result.
