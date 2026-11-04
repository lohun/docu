# Contributing

## Before you start

- The backend is a FastAPI application targeting Python 3.13.
- The current behavior, including known defects, is documented in [`docs/`](docs/README.md). If a change alters behavior, update the relevant page and [`docs/reference/feature-status.md`](docs/reference/feature-status.md).
- Do not commit secrets, real database URLs, API keys, or generated `.env` files.

## Development setup

See [`docs/development/setup.md`](docs/development/setup.md).

Short version:

```bash
python3.13 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
DOCVERSION_ENV_FILE=.env alembic upgrade head
DOCVERSION_ENV_FILE=.env uvicorn app.main:app --reload
```

## Tests

See [`docs/development/testing.md`](docs/development/testing.md).

```bash
DOCVERSION_ENV_FILE=/tmp/empty.env pytest
```

The integration fixtures create an ephemeral PostgreSQL cluster when server binaries are available. If `DOCVERSION_TEST_DATABASE_URL` is set, the suite uses that database and truncates its application tables between tests. Never point it at production.

## Pull requests

1. Keep changes scoped and explain the behavior change.
2. Add or update tests for changed behavior.
3. Run the relevant test subset and report the command.
4. Update documentation and the feature-status matrix when behavior changes.
5. Do not reformat unrelated files.

## Migrations

- Add migrations with the models in the same change.
- Include a working `downgrade()` where the change is reversible.
- Do not edit an already-deployed migration; add a new revision.
- See [`docs/development/migrations.md`](docs/development/migrations.md).

## Commit and review conventions

- Write commit messages in the imperative mood.
- Do not commit `.coverage`, snapshot blobs, git exports, or local environment files.
- Security-sensitive changes (auth, tenancy, SSRF, token handling, secrets) need a second reviewer.
