# Testing

**Audience:** contributors
**Last verified:** 2026-11-04

## Test stack

- `pytest` with `pyproject.toml` settings: `pythonpath = ["."]`, `testpaths = ["tests"]`.
- Async tests use `@pytest.mark.anyio`; the AnyIO pytest plugin supplies the runner. `pytest-asyncio` is not a dependency.
- HTTP tests use `httpx.AsyncClient` with `ASGITransport`; no live server is started.
- PostgreSQL tests use the real database, not SQLite.
- Playwright and Cloudinary are mocked or bypassed in the default suite.

There are **223 test functions** across `tests/`.

## Running

```bash
source venv/bin/activate
pytest
```

Useful selections:

```bash
pytest tests/test_auth_dependencies.py
pytest tests/test_csrf.py -vv
pytest -k "pipeline and not playwright"
pytest -x
pytest --durations=10
```

The suite does not require a configured `.env`. `conftest.py` points `DOCVERSION_ENV_FILE` at an empty temporary file before importing the app, so tests never use a developer or production env file. It also forces `DOCVERSION_STORAGE_BACKEND=local`.

## Database behavior

### Default: ephemeral cluster

If `DOCVERSION_TEST_DATABASE_URL` is unset, the session fixture:

1. Finds `postgres`, `initdb`, `pg_ctl`, and `createdb`, preferring `/usr/lib/postgresql/*/bin`.
2. Creates a temporary cluster under `/tmp/docversion-pg-*`.
3. Uses `trust` authentication on `127.0.0.1` with a random port.
4. Creates the `docversion` database.
5. Runs `alembic upgrade head`.
6. Drops the cluster at session end.

If the server binaries are missing, database-dependent tests **skip** with:

```text
PostgreSQL server binaries not found; DB tests skipped
```

Install the `postgresql` server package to run them. `initdb` must not run as root.

### External database

```bash
DOCVERSION_TEST_DATABASE_URL=postgresql+asyncpg://user:pass@host:5432/db pytest
```

The fixture runs `alembic upgrade head` against that URL and **truncates every application table after each test**:

```text
doc_updates, run_logs, diffs, snapshots, sources, docs,
refresh_tokens, org_memberships, users, org_llm_usage, organizations
```

Use only a disposable, dedicated test database. Never point this at development or production.

## Fixtures

| Fixture | Scope | Purpose |
|---|---|---|
| `database_url` | session | Ephemeral cluster or external URL; runs migrations |
| `session_factory` | function | Async session factory; truncates tables after each test |
| `client` | function | App with overridden `get_session`, wrapped in `CSRFClient` |
| `_reset_rate_limiter` | function, autouse | Resets slowapi state after each test |

`CSRFClient` performs `GET /auth/csrf` before the first unsafe request and sends the cookie value as `X-CSRF-Token`, mirroring a browser SPA. If a test sets the header explicitly, the client sends the request unchanged.

## Test layout

| Area | Files |
|---|---|
| Auth, CSRF, sessions | `test_auth_dependencies.py`, `test_csrf.py`, `test_refresh_reuse.py`, `test_password_reset_api.py`, `test_security_hardening.py` |
| Tenancy and memberships | `test_membership_service.py`, `test_membership_api.py` |
| Sources and run-now | `test_sources_api.py`, `test_run_now_api.py` |
| Pipeline and diffs | `test_pipeline_phase0.py`, `test_pipeline_integration.py`, `test_e2e_pipeline.py`, `test_retention_job.py` |
| Adapters and scraper | `test_openapi_adapter.py`, `test_webapp_adapter.py`, `test_scrape_adapter.py`, `test_worker_pool_recursion.py`, `test_playwright_pool.py`, `test_selenium_pool.py` |
| LLM and quota | `test_llm_client.py`, `test_llm_queue.py`, `test_quota_enforcement.py` |
| Storage and publishing | `test_cloudinary_store.py`, `test_db_publish.py`, `test_git_export.py` |
| Migrations | `test_alembic_roundtrip.py` |

Exact filenames may change; list them with `find tests -name 'test_*.py'`.

## What the suite does not catch

A green run does **not** mean the system is correct. Known uncovered or masked defects:

- `/health` always returns 503 because `app/db.py` references undefined `text`. Health tests mock `database_is_ready`.
- Invites cannot be completed; the suite covers token mechanics, not a usable onboarding flow.
- Admins can promote to owner, demote owners, and remove the sole owner.
- SSRF redirect destinations are not revalidated.
- `NO_CHANGE_NEEDED` and `REJECTED_UNSAFE_CONTENT` are not treated as sentinels.
- Multiple workers and hosts are unsafe.
- No scheduler entrypoint runs retention or periodic pipelines.
- No pagination on list endpoints.
- The backup script's password logging and shell `source` behavior are not tested.
- Schema drift between the migration chain and models is not fully policed.

See [Known limitations](../known-limitations.md).

## Adding tests

- Place tests in `tests/`.
- Use `@pytest.mark.anyio` for async tests.
- Request `client` for HTTP tests and `session_factory` for direct database setup.
- Set `DOCVERSION_SNAPSHOT_STORAGE_DIR` to `tmp_path` for tests that write snapshots.
- Monkeypatch `pipeline_module.get_adapter`, `LLMClient`, or `get_llm_queue` rather than calling external services.
- Do not rely on ordering between tests; tables are truncated after each test.
- Reset module-level singletons or counters if your test mutates them; the rate limiter is the only automatic reset.
- For tenant-isolation tests, create two organizations and assert cross-tenant access returns 403/404.

## Continuous integration

The repository has no committed CI configuration. A minimal pipeline should:

1. Install Python 3.13 and PostgreSQL.
2. Install `requirements.txt`.
3. Install the Chromium browser only if running browser tests.
4. Run `pytest`.
5. Optionally run `alembic upgrade head` against a smoke database.

Do not inject production secrets into CI.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| All DB tests skipped | No PostgreSQL server binaries | Install `postgresql` |
| `initdb: cannot be run as root` | Tests run as root | Run as a normal user |
| `alembic upgrade head` fails in fixture | Migration drift | Fix migrations before testing |
| All tests hang | A test opened a real browser/network call | Mock the adapter or LLM |
| Rate-limit test leaks into another | Missing reset | Use the autouse fixture; avoid module-level clients |
| Async test not run | Missing `@pytest.mark.anyio` | Add the marker |
