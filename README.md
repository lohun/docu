# docu

`docu` (application name `docversion`) is a self-hosted, multi-tenant service that watches API specifications and web pages, detects meaningful changes, and automatically updates generated documentation with an LLM.

It is a FastAPI backend. There is no bundled frontend; users interact through the REST API, the generated Swagger UI, or `curl`. Source fetching and documentation generation run through adapters, diff engines, and an NVIDIA-hosted language model.

## What it does

- Registers sources per organization: OpenAPI documents (JSON or YAML) and web pages.
- Fetches and normalizes each source, hashes it, and stores a snapshot.
- Computes a structured OpenAPI change list or a unified text diff.
- Skips cosmetic changes using a triviality threshold.
- Asks an LLM to rewrite only the affected section of the generated document.
- Stores every published change as an append-only audit row.
- Serves generated documents through an authenticated API, and through a public custom-domain route.

## Current status

The backend is implemented and has a 223-function test suite. The documentation in [`docs/`](docs/README.md) describes the code as it exists, including known gaps.

Important current limitations:

- **The scheduler cannot be deployed yet.** The scheduler class exists, but no process entrypoint starts it.
- **`GET /health` always returns 503.** The database probe calls an unimported `text` symbol, and the route converts that error into a 503.
- **Invitations are incomplete.** The API returns an invitation token but does not send email, and an invited user cannot set a password.
- **No frontend is included.** Usage is API-first.
- **No API configures custom domains or git export.** Those fields are currently database/ops-managed.

See [`docs/known-limitations.md`](docs/known-limitations.md) for details, symptoms, and workarounds.

## Requirements

- Linux host (the deployment guide targets Ubuntu/Debian bare metal)
- Python 3.13
- PostgreSQL 16 or 18 for local development, or a Supabase project for production
- Nginx and certbot for production TLS
- Playwright Chromium or Selenium Chrome for JavaScript-rendered pages (optional at runtime; the scraper falls back to HTTP)

## Quickstart (local, with PostgreSQL)

From the repository root:

```bash
python3.13 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Edit .env with your local database URL and secrets.

DOCVERSION_ENV_FILE=.env alembic upgrade head
DOCVERSION_ENV_FILE=.env uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/openapi.json` for the API schema, or `http://127.0.0.1:8000/docs` for Swagger UI.

The full walkthrough, including database creation, email verification, CSRF, and a first source, is in [`docs/getting-started.md`](docs/getting-started.md).

## Documentation

| Document | Audience |
|---|---|
| [Documentation index](docs/README.md) | Everyone |
| [Getting started](docs/getting-started.md) | Developers trying the stack |
| [Installation](docs/installation.md) | Operators installing on a server |
| [Configuration](docs/configuration.md) | Operators and developers |
| [Deployment](docs/deployment.md) | Operators deploying with systemd and Nginx |
| [Architecture](docs/architecture.md) | Engineers reviewing the build |
| [User guide](docs/user-guide/concepts.md) | API consumers and organization admins |
| [API reference](docs/api/README.md) | API consumers |
| [Operations](docs/operations/runbook.md) | On-call operators |
| [Development](docs/development/setup.md) | Contributors |
| [Known limitations](docs/known-limitations.md) | Everyone |

## Repository layout

```
app/
  adapters/      OpenAPI, scrape, and webapp source adapters
  auth/          password auth, JWTs, refresh tokens, org roles
  diff/          OpenAPI and text diff engines
  jobs/          90-day snapshot/diff retention
  llm/           NVIDIA client, Fernet key storage, metering, queue
  models/        SQLAlchemy models
  publish/       database publish, section replacement, git mirror
  routers/       auth, memberships, sources, documents
  scheduler/     APScheduler wrapper and the pipeline
  scraper/       Playwright/Selenium/HTTP scraping worker pool
  storage/       local-disk and Cloudinary snapshot stores
alembic/         migrations
docs/            documentation
scripts/         backup, heartbeat, snapshot migration
tests/           pytest suite
```

## License

MIT. See [`LICENSE`](LICENSE).

## Contributing

See [`CONTRIBUTING.md`](CONTRIBUTING.md) and [`docs/development/setup.md`](docs/development/setup.md).
