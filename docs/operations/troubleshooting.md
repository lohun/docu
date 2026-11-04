# Troubleshooting

**Audience:** operators, developers
**Last verified:** 2026-11-04

Start with the symptom table, then use the detailed sections. Always check `journalctl -u docversion` and the latest source run.

## Symptom index

| Symptom | Likely cause | Section |
|---|---|---|
| Service exits at startup | Production validation or env loading | [Startup](#startup-failures) |
| `/health` returns 503 | Known defect, not necessarily a DB failure | [Health](#health-always-503) |
| Every request 500s | Database unreachable or schema mismatch | [Database](#database-failures) |
| Login returns 403 | Unverified email, disabled account, or CSRF | [Auth](#authentication-failures) |
| 403 on source create | Missing/stale CSRF or role too low | [CSRF](#csrf-failures) |
| Public docs 404 | Host mismatch or unverified domain | [Public docs](#public-document-404) |
| 429 for everyone | Proxy headers not trusted | [Rate limits](#rate-limits) |
| Run returns 202 but nothing happened | Failure hidden in run log | [Runs](#runs-fail-silently) |
| Document empty | No LLM key or initial generation skipped | [Empty docs](#documents-are-empty) |
| Literal sentinel in doc | Model sentinel not handled | [Sentinels](#sentinel-content-in-documents) |
| Invited user cannot log in | Invite flow incomplete | [Invites](#invited-user-cannot-log-in) |
| Scrape missing content | No Chromium or bot blocking | [Scraping](#scraping-problems) |
| Nginx 502/504 | API down or run exceeds proxy timeout | [Proxy](#nginx-502-or-504) |
| Email not received | SMTP disabled or relay rejected | [Email](#email-not-delivered) |
| Migration fails | Schema drift or bad credential | [Migrations](#migration-failures) |

## Startup failures

Check:

```bash
sudo systemctl status docversion --no-pager
sudo journalctl -u docversion --since "10 minutes ago" --no-pager
```

Common causes:

- `DOCVERSION_ENV_FILE` not exported or file unreadable by `docversion`.
- Production guard: short/default JWT secret, explicitly insecure cookies, or Cloudinary backend without URL.
- Invalid database URL, especially unencoded password characters.
- Missing `slowapi`, `openai`, `playwright`, or another dependency.
- Snapshot or git export directory not writable.
- Wrong Python version or a broken virtualenv.

Verify settings manually:

```bash
sudo -u docversion env DOCVERSION_ENV_FILE=/etc/docversion/.env \
  /opt/docversion/venv/bin/python -c \
  'from app.config import get_settings; s=get_settings(); print(s.environment, s.database_url.split("@")[-1])'
```

Never print the full database URL or secrets in shared logs.

## Health always 503

`GET /health` is broken. `app/db.py` calls `text` without importing it, catches the resulting `NameError`, and returns 503.

Use:

```bash
sudo -u docversion env DOCVERSION_ENV_FILE=/etc/docversion/.env \
  bash /opt/docversion/scripts/db_heartbeat.sh
```

Do not "fix" monitoring by ignoring 503s from every endpoint; use a real probe.

## Database failures

Symptoms: 500s on authenticated routes, connection errors, heartbeat failure.

1. Check the heartbeat.
2. Test the URL with `psql` from the host.
3. For Supabase, check project status and pooler limits.
4. Confirm `DOCVERSION_DATABASE_SSLMODE=require`.
5. Confirm the session pooler on `5432`, not the transaction pooler on `6543`.
6. Confirm migrations are at head.
7. Check for too many connections; lower `DOCVERSION_DATABASE_POOL_SIZE`.

Test without exposing the password:

```bash
PING_URL="${DOCVERSION_DATABASE_URL/postgresql+asyncpg:\/\//postgresql://}"
PING_URL="${PING_URL/postgresql+psycopg2:\/\//postgresql://}"
psql "$PING_URL" -c "SELECT 1;"
```

The app URL contains `+asyncpg`; `psql` uses libpq and rejects it. Convert to `postgresql://` for direct tests.

## Authentication failures

### `401 invalid credentials`

- Wrong password or unknown email.
- An invited user with an empty password hash.
- A user whose organization membership was removed: login joins memberships, so it cannot find the user.

### `403 email not verified`

The user exists but `email_verified_at` is null. Complete verification, or seed a verified user. Password reset does not verify the email.

### `403 account disabled`

`users.is_active` is false. Check the row and whether an invite or administrative action disabled it.

### Login succeeds but the next request is 401

- The access cookie was not stored (wrong domain, `Secure` over HTTP, cross-site settings).
- The access token expired and the client did not refresh.
- `token_version` changed after a password reset.
- The cookie is scoped to a different host than the API.

Check the browser's cookie domain and the `Set-Cookie` headers.

## CSRF failures

Response:

```json
{"detail": "invalid or missing CSRF token"}
```

Causes:

- No `GET /auth/csrf` before the first unsafe request.
- Header does not exactly match the cookie.
- Cookie was rotated by login or refresh and the client reused the old header.
- Cookie not sent because of `SameSite`/domain/HTTPS issues.
- A proxy strips the `X-CSRF-Token` header.

Fix the client sequence:

```text
GET /auth/csrf -> read cookie -> send header
POST /auth/login -> re-read rotated cookie
```

## Role and tenancy errors

- `403 role 'viewer' is insufficient for 'member'`: the caller's role is too low.
- `403` from `/orgs/{id}` when the caller is not a member.
- `404` for an object id that belongs to another organization.

Do not treat a `404` as proof the object does not exist globally.

## Public document 404

```bash
curl -i -H 'Host: docs.customer.example' \
  http://127.0.0.1:8000/docs/pet-store-api
```

Check:

- `Host` reaches the app unchanged.
- `custom_domain` matches exactly, without a trailing dot.
- `custom_domain_verified_at` is set.
- The slug exists in that organization.
- No duplicate `custom_domain` rows.
- The certificate covers the domain.
- You are not using the API hostname unless it is a verified domain.

## Rate limits

If every client shares one bucket, Nginx is not passing `X-Forwarded-For` or Uvicorn is not trusting it.

Required:

```text
uvicorn --proxy-headers --forwarded-allow-ips=127.0.0.1
```

and:

```nginx
proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
```

The limiter is in memory; restarting clears counters. Multiple workers make limits inconsistent.

## Runs fail silently

`run-now` always returns 202. Check:

```http
GET /orgs/{org_id}/sources/{source_id}/runs
```

Look at `outcome` and `error_message`.

Common outcomes:

- `failed`: fetch, parse, LLM, or publisher error.
- `success_skipped`: no NVIDIA key.
- `success_quota_rejected`: over quota.
- `skipped`: another run held the process-local lock.
- `success_no_change`: hash matched.
- `success_trivial`: below the 2% threshold or whitespace-only.

A failed run may have persisted a snapshot. The next run compares against it, which can hide the original change.

## Documents are empty

Possible causes:

- No LLM key: run outcome `success_skipped`.
- Empty or unreadable source content.
- The model returned an empty or sentinel initial document.
- The first run created the doc but publishing failed.

Check the run log and history. Without a key, expect `success_skipped` and no `initial` row. Configure the key, verify the source fetch, and re-run.

## Sentinel content in documents

The model may return `NO_CHANGE_NEEDED` or `REJECTED_UNSAFE_CONTENT`. The publisher does not special-case these values and can write them as content.

Workaround:

1. Identify the bad `doc_updates` row.
2. Correct `docs.current_content_md` manually in the database.
3. Consider disabling the source until the prompt or code is fixed.
4. Report the behavior; this is a known defect.

## Invited user cannot log in

Expected. The invite flow creates a user with no password, sends no email, and has no set-password endpoint. Password reset does not verify the email.

Onboard by registration or a controlled admin process.

## Scraping problems

Symptoms: missing text, no-change results, timeouts.

- Install Chromium and OS dependencies.
- Test with `curl` to see whether content is server-rendered.
- Check bot blocking and rate limits.
- Narrow `css_scope_selector`.
- Reduce the site size; crawls are capped at 25 pages.
- Check the 30-second page timeout.
- Remember the HTTP fallback misses JavaScript-rendered content.

## Nginx 502 or 504

- 502: API process down or not listening on `127.0.0.1:8000`.
- 504: a long `run-now` exceeded the proxy timeout.

Check:

```bash
sudo systemctl status docversion
sudo ss -ltnp | grep 8000
sudo tail -n 50 /var/log/nginx/error.log
```

Raise `proxy_read_timeout` to at least 360 seconds. A 504 does not prove the run stopped; check run history.

## Email not delivered

- `DOCVERSION_SMTP_HOST` empty: the email is skipped, and the API still reports success.
- Wrong relay credentials or port.
- The relay requires implicit TLS on 465; only STARTTLS is implemented.
- `DOCVERSION_MAIL_FROM` rejected by the relay.
- Spam filtering.
- `DOCVERSION_FRONTEND_URL` points to a host the recipient cannot reach.

Test with a real mailbox. The backend does not log the raw token at INFO level.

## Migration failures

```bash
sudo -u docversion sh -c \
  'cd /opt/docversion && DOCVERSION_ENV_FILE=/etc/docversion/.env venv/bin/alembic current'
```

- `Can't locate revision`: wrong code/migration set.
- Connection errors: env file not loaded or URL wrong.
- Duplicate column/table: schema was changed outside Alembic.
- FK violation during downgrade/upgrade: orphan rows; inspect before forcing.

Restore a backup rather than hand-editing `alembic_version` unless you fully understand the schema.

## Git export failures

- `git_export_enabled` is false by default and has no API.
- Missing or invalid `git_repo_url` on the organization.
- No credentials for the remote.
- Dirty checkout or merge conflict.
- Directory permissions.

Failures are logged and do not roll back the database publish. Check `docs.last_git_export_commit` and the export directory.

## Cloudinary failures

- Bad `DOCVERSION_CLOUDINARY_URL`.
- Private asset permissions or plan limits.
- Network egress restrictions.
- References point to a different cloud after migration.

Database publishing can succeed while the Cloudinary mirror fails. Check logs and the document row.

## Getting more detail

- Set `DOCVERSION_LOG_LEVEL=DEBUG` temporarily; restart.
- Set `DOCVERSION_DEBUG=true` only in a safe environment; it echoes SQL and exception strings.
- Reproduce with `curl`.
- Inspect the latest `run_logs`, `doc_updates`, and `diffs` rows.
- Capture the commit and Alembic revision before escalating.
