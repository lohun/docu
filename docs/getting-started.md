# Getting started

**Audience:** developers and evaluators
**Last verified:** 2026-11-04 (code inspection; commands not executed in this repository's absent virtualenv)

This page takes a clean Linux machine to a running local API, a verified user, and one tracked source. It uses a local PostgreSQL database. For a production host, use [Installation](installation.md) and [Deployment](deployment.md).

## 1. Prerequisites

- Python 3.13
- PostgreSQL 16 or 18, with `postgres`, `initdb`, `pg_ctl`, `createdb`, `psql`, and `pg_dump` available
- `git`
- A C compiler and Python headers if your platform does not provide wheels for `asyncpg` or `psycopg2-binary`
- Optional: Playwright Chromium or Selenium Chrome for JavaScript-heavy pages

Check Python:

```bash
python3.13 --version
```

## 2. Create a database

Create a login role and database. The example URL in `.env.example` uses the password `docversion`; choose a real password outside local development.

```bash
sudo -u postgres psql -c "CREATE ROLE docversion LOGIN PASSWORD 'docversion' CREATEDB;"
sudo -u postgres createdb -O docversion docversion
```

Verify:

```bash
psql "postgresql://docversion:docversion@localhost:5432/docversion" -c "SELECT 1;"
```

## 3. Create the Python environment

From the repository root:

```bash
python3.13 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

`requirements.txt` is the supported install path. `pyproject.toml` and `uv.lock` also exist, but the two manifests are not guaranteed to describe identical environments.

Optional browser support:

```bash
python -m playwright install chromium
```

On a minimal server you may also need the OS libraries:

```bash
sudo python -m playwright install-deps chromium
```

To use Selenium instead, install Chrome and set `DOCVERSION_HEADLESS_BROWSER=selenium`; Selenium Manager resolves the matching driver automatically.

Without a browser engine, web-page sources fall back to plain HTTP fetching. Pages that require JavaScript execution will not render correctly.

## 4. Configure the environment

```bash
cp .env.example .env
```

At minimum, set:

```dotenv
DOCVERSION_ENVIRONMENT=development
DOCVERSION_DATABASE_URL=postgresql+asyncpg://docversion:docversion@localhost:5432/docversion
DOCVERSION_DATABASE_SSLMODE=
DOCVERSION_JWT_SECRET_KEY=replace-with-a-long-random-value
DOCVERSION_SNAPSHOT_STORAGE_DIR=./snapshots
DOCVERSION_GIT_EXPORT_BASE_DIR=./git-exports
```

The application reads the file named by the `DOCVERSION_ENV_FILE` environment variable and otherwise falls back to `.env` in the current working directory. If you use a file elsewhere, export the path for every command:

```bash
export DOCVERSION_ENV_FILE=/absolute/path/to/.env
```

Do not put real production secrets in `.env`; see [Configuration](configuration.md).

## 5. Apply migrations

```bash
alembic upgrade head
```

If the command targets the wrong database, check that `DOCVERSION_ENV_FILE` is exported and that `DOCVERSION_DATABASE_URL` is present in that file.

Verify the main tables:

```bash
psql "postgresql://docversion:docversion@localhost:5432/docversion" -c "\dt"
```

## 6. Start the API

```bash
uvicorn app.main:app --reload
```

Open:

- `http://127.0.0.1:8000/` - application name
- `http://127.0.0.1:8000/openapi.json` - machine-readable API schema
- `http://127.0.0.1:8000/docs` - Swagger UI

`GET /health` currently returns `503` even when the database is reachable. This is a known defect, not a database failure. Use the heartbeat script instead:

```bash
DOCVERSION_ENV_FILE=.env scripts/db_heartbeat.sh
```

## 7. Create a verified development user

Registration creates a user and a personal organization, but login requires a verified email address. With no SMTP host configured, the verification email is skipped and the token is not recoverable through the API. For local development, seed a verified user directly:

```bash
DOCVERSION_ENV_FILE=.env python - <<'PY'
import asyncio
from datetime import datetime, timezone
from sqlalchemy import select

from app.db import SessionLocal
from app.auth.service import register_user
from app.models.user import User

EMAIL = "dev@example.com"
PASSWORD = "local-password-123"

async def main() -> None:
    async with SessionLocal() as session:
        existing = await session.scalar(select(User).where(User.email == EMAIL))
        if existing is None:
            await register_user(session, EMAIL, PASSWORD)
        user = await session.scalar(select(User).where(User.email == EMAIL))
        user.email_verified_at = datetime.now(timezone.utc)
        await session.commit()
        print(f"verified user {user.id}: {user.email}")

asyncio.run(main())
PY
```

Registration also creates an organization whose slug is derived from the email local part. There is no endpoint to create additional organizations.

For a production-style email flow, configure SMTP and set `DOCVERSION_FRONTEND_URL` to the page that reads `?token=` from the verification link. See [Authentication](user-guide/authentication.md).

## 8. Log in with CSRF and cookies

Every state-changing request needs the signed double-submit CSRF header. Use a cookie jar:

```bash
curl -sS -c cookies.txt http://127.0.0.1:8000/auth/csrf
CSRF=$(awk '$6 == "csrf_token" {print $7}' cookies.txt)

curl -sS -b cookies.txt -c cookies.txt \
  -H "X-CSRF-Token: $CSRF" \
  -H "Content-Type: application/json" \
  -d '{"email":"dev@example.com","password":"local-password-123"}' \
  http://127.0.0.1:8000/auth/login
```

The response includes the user and their organizations. Save the organization id:

```bash
ORG_ID=1
```

## 9. Add a source

The target URL must be a public `http` or `https` URL. Loopback, private, link-local, and reserved addresses are rejected.

```bash
CSRF=$(awk '$6 == "csrf_token" {print $7}' cookies.txt)

curl -sS -b cookies.txt -c cookies.txt \
  -H "X-CSRF-Token: $CSRF" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Pet Store API",
    "type": "openapi",
    "target_url": "https://petstore3.swagger.io/api/v3/openapi.json",
    "fetch_interval_seconds": 300
  }' \
  "http://127.0.0.1:8000/orgs/${ORG_ID}/sources"
```

`fetch_interval_seconds` has a minimum of 300.

## 10. Trigger a run

```bash
curl -sS -b cookies.txt -c cookies.txt \
  -H "X-CSRF-Token: $CSRF" \
  -X POST \
  "http://127.0.0.1:8000/orgs/${ORG_ID}/sources/1/run-now"
```

The route returns `202` with `{"status": "enqueued"}`, but the pipeline runs inline before the response. A slow fetch delays the request. The run is recorded in `run_logs`:

```bash
curl -sS -b cookies.txt "http://127.0.0.1:8000/orgs/${ORG_ID}/sources/1/runs"
```

Outcomes include `success_initial_doc`, `success`, `success_no_change`, `success_trivial`, `success_skipped`, `success_quota_rejected`, `skipped`, and `failed`.

If no NVIDIA API key is configured, the run can end as `success_skipped` and the generated document remains empty. Configure `DOCVERSION_NVIDIA_API_KEY` or `DOCVERSION_NVIDIA_API_KEY_ENCRYPTED` plus `DOCVERSION_FERNET_MASTER_KEY` to enable LLM generation.

## 11. Read generated documents

```bash
curl -sS -b cookies.txt "http://127.0.0.1:8000/orgs/${ORG_ID}/docs"
curl -sS -b cookies.txt "http://127.0.0.1:8000/orgs/${ORG_ID}/docs/1"
curl -sS -b cookies.txt "http://127.0.0.1:8000/orgs/${ORG_ID}/docs/1/history"
```

A document is created lazily by the first pipeline run for a source. It does not exist immediately after source creation.

## 12. Stop and clean up

Stop `uvicorn` with Ctrl-C. If you created a disposable database, drop it:

```bash
sudo -u postgres dropdb docversion
sudo -u postgres psql -c "DROP ROLE docversion;"
```

## Next steps

- Read [Concepts](user-guide/concepts.md) and the [API overview](api/README.md).
- Review [Known limitations](known-limitations.md) before relying on runs or invitations.
- For a server install, continue with [Installation](installation.md).
