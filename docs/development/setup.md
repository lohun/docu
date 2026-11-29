# Development setup

**Audience:** contributors
**Last verified:** 2026-11-04

## 1. Prerequisites

- Linux or macOS
- Python 3.13
- PostgreSQL 16 or 18 server binaries (`postgres`, `initdb`, `pg_ctl`, `createdb`)
- Git
- A C compiler for source builds

The test suite creates its own ephemeral PostgreSQL cluster, so no running server is required for tests if the binaries are installed. For running the app, you need a database.

Ubuntu/Debian:

```bash
sudo apt-get install -y python3.13 python3.13-venv python3.13-dev \
  build-essential libpq-dev postgresql postgresql-client git
```

On distributions without Python 3.13, install it from a trusted source or build it. Do not use 3.12.

## 2. Clone and install

```bash
git clone https://github.com/lohun/docu.git
cd docu

python3.13 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

`pyproject.toml` also declares dependencies and pytest settings, but it has no build system and the project is not installed as a package. Run commands from the repository root so `app` is importable. `pyproject.toml` sets `pythonpath = ["."]` for pytest.

Optional Playwright:

```bash
python -m playwright install chromium
```

Optional Selenium: install Chrome, then set `DOCVERSION_HEADLESS_BROWSER=selenium`. Selenium Manager resolves the matching driver automatically.

## 3. Create a local database

```bash
sudo -u postgres psql -c "CREATE ROLE docversion LOGIN PASSWORD 'docversion' CREATEDB;"
sudo -u postgres createdb -O docversion docversion
```

Or use any PostgreSQL instance and set the URL accordingly.

## 4. Configure

```bash
cp .env.example .env
```

Development minimum:

```dotenv
DOCVERSION_ENVIRONMENT=development
DOCVERSION_DATABASE_URL=postgresql+asyncpg://docversion:docversion@localhost:5432/docversion
DOCVERSION_DATABASE_SSLMODE=
DOCVERSION_JWT_SECRET_KEY=dev-only-change-me
DOCVERSION_SNAPSHOT_STORAGE_DIR=./snapshots
DOCVERSION_GIT_EXPORT_BASE_DIR=./git-exports
```

The app reads `.env` from the working directory by default. Use an explicit path when needed:

```bash
export DOCVERSION_ENV_FILE=$PWD/.env
```

Never point a development env file at production. The test suite overrides the env file with an empty temporary file to prevent this.

## 5. Migrate

```bash
alembic upgrade head
alembic current
```

`alembic/env.py` loads `DOCVERSION_DATABASE_URL` through the app settings, so the same env file is used.

## 6. Run

```bash
uvicorn app.main:app --reload
```

- `http://127.0.0.1:8000/docs` - Swagger UI
- `http://127.0.0.1:8000/openapi.json` - schema
- `http://127.0.0.1:8000/` - app name

Use one worker. The pipeline lock and rate limiter are process-local.

`GET /health` returns 503 by design of the current bug; use the heartbeat script instead.

## 7. Seed a user

Registration requires email verification. With no SMTP, the raw token is lost. Seed a verified user with the snippet in [Getting started](../getting-started.md#7-create-a-verified-development-user), or run a local SMTP catcher.

## 8. Repository layout

```text
app/
  adapters/     openapi.py, scrape.py, webapp.py, base.py
  auth/         service.py, dependencies.py, tokens.py, cookies.py
  diff/         openapi_diff.py, text_diff.py, base.py
  jobs/         retention.py
  llm/          client.py, key_store.py, metering.py, queue.py
  models/       SQLAlchemy models
  publish/      db_publish.py, section_apply.py, git_export.py
  routers/      auth.py, memberships.py, sources.py, docs.py
  scheduler/    scheduler.py, pipeline.py
  scraper/      worker pool
  storage/      local and Cloudinary stores
  config.py
  db.py
  main.py
  security.py
alembic/versions/
docs/
scripts/
tests/
```

## 9. Code conventions

- Follow the surrounding style; the codebase uses type hints and async SQLAlchemy.
- Keep routes thin; put reusable business logic in services or the pipeline.
- Always include `org_id` in tenant-scoped queries.
- Do not log secrets or full request bodies.
- Use the existing settings pattern; add new variables to `Settings`, `.env.example`, and the environment reference.
- Do not add comments unless they explain non-obvious behavior. The code currently includes some explanatory comments; match that level.
- Keep `datetime` values timezone-aware (`datetime.now(timezone.utc)`).

## 10. Useful commands

```bash
# Run all tests
pytest

# One file
pytest tests/test_auth.py

# One test
pytest tests/test_auth.py::test_login_sets_cookies -vv

# Stop on first failure
pytest -x

# Show slow tests
pytest --durations=10

# Alembic
alembic current
alembic history
alembic upgrade head
alembic downgrade -1

# Lint/format
# No linter or formatter is configured in the repository.
```

There is no configured lint, format, type-check, or coverage gate. If you add one, document the command in `CONTRIBUTING.md`.

## 11. IDE notes

- Set the interpreter to `venv/bin/python`.
- Set the working directory to the repository root.
- Do not let the IDE auto-load a different `.env` into the app process; `DOCVERSION_ENV_FILE` controls it.
- Exclude `snapshots/`, `git-exports/`, and `.venv/` from indexing.

## 12. Common setup problems

| Problem | Fix |
|---|---|
| `ModuleNotFoundError: app` | Run from the repo root or set `PYTHONPATH=.` |
| Alembic targets the wrong DB | Export `DOCVERSION_ENV_FILE`; check `DOCVERSION_DATABASE_URL` |
| Tests skip DB tests | Install PostgreSQL server binaries; the fixture needs `initdb` |
| `slowapi` missing | Install `requirements.txt`, not only FastAPI |
| Playwright browser missing | `python -m playwright install chromium` |
| Permission denied on snapshots | Use a writable `DOCVERSION_SNAPSHOT_STORAGE_DIR` |
| Login says email not verified | Seed a verified user or configure SMTP |

## 13. Before opening a pull request

- Run the relevant tests.
- Update the docs for behavior changes.
- Update the feature-status matrix and known-limitations page if applicable.
- Add a migration for model changes.
- Do not commit secrets, `.env`, snapshots, or generated exports.
