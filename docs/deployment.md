# Deployment

**Audience:** operators
**Last verified:** 2026-11-04

This page covers how to deploy and operate `docu` as a production service. Step-by-step host setup is in [Installation](installation.md); this page focuses on topology, release procedure, and production constraints.

## 1. Supported topology

```text
Internet
  |
  v
Nginx (TLS, Host preservation, long proxy timeouts)
  |
  v
Uvicorn, 1 worker, 127.0.0.1:8000
  |
  +--> PostgreSQL or Supabase
  +--> local snapshot disk or Cloudinary
  +--> NVIDIA NIM API
  +--> optional git export mirror
```

This is the only topology the current code supports safely. In particular:

- **Do not run multiple API workers or multiple API hosts.** Source locks, the LLM queue, and slowapi counters are process-local. Two workers can run the same source at once, double LLM spend, and bypass rate limits.
- **Do not add a scheduler service.** `DocVersionScheduler` is a class without an entrypoint. Nothing schedules periodic runs, retention, or git sync.
- **Do not put the API behind a proxy that rewrites `Host`.** Public documents resolve the tenant from the `Host` header.
- **Do not use the transaction pooler port `6543` with asyncpg** unless you have verified prepared-statement behavior. Prefer the session pooler on `5432`.

Horizontal scaling requires shared locking, a shared rate-limit store, and a separately deployed scheduler. None is implemented.

## 2. Environments

| Environment | Purpose | Settings |
|---|---|---|
| Local | Development | `environment=development`, local DB, local disk |
| Staging | Pre-production validation | `environment=production`, non-production data, same shape as production |
| Production | Live traffic | `environment=production`, managed DB, backups, TLS |

Use separate databases, JWT secrets, Fernet keys, NVIDIA keys, and storage prefixes. Never copy production snapshots or user rows into staging without anonymization.

There is no feature-flag system. Configuration changes require a restart.

## 3. Release procedure

### Before the release

1. Record the current commit and Alembic revision:
   ```bash
   cd /opt/docversion
   sudo -u docversion git rev-parse HEAD
   sudo -u docversion sh -c 'cd /opt/docversion && DOCVERSION_ENV_FILE=/etc/docversion/.env venv/bin/alembic current'
   ```
2. Take a database backup. See [Backups and restore](operations/backups-and-restore.md).
3. Review the diff for migrations and configuration changes.
4. Confirm the target environment has the required variables.

### Deploy

There is a brief outage because the service is stopped to avoid running two code versions against one database. This is acceptable for the current single-host design.

```bash
sudo systemctl stop docversion

sudo -u docversion git -C /opt/docversion fetch --all --prune
sudo -u docversion git -C /opt/docversion checkout <release-tag-or-commit>
sudo -u docversion /opt/docversion/venv/bin/pip install -r /opt/docversion/requirements.txt

sudo -u docversion sh -c \
  'cd /opt/docversion && DOCVERSION_ENV_FILE=/etc/docversion/.env venv/bin/alembic upgrade head'

sudo systemctl start docversion
```

### After the release

```bash
sudo systemctl status docversion --no-pager
sudo journalctl -u docversion --since "5 minutes ago" --no-pager
curl -fsS https://api.example.com/openapi.json >/dev/null && echo "api ok"
sudo -u docversion env DOCVERSION_ENV_FILE=/etc/docversion/.env \
  bash /opt/docversion/scripts/db_heartbeat.sh
```

Then perform an authenticated smoke test: log in through the frontend or API, list sources, and fetch one document. Do not use `GET /health`; it always reports `503`.

### Rollback

If the release fails before migrations, check out the previous commit, reinstall dependencies, restart, and verify.

If migrations ran, prefer a forward fix. If you must roll back a migration, confirm the previous revision supports the current schema and run `alembic downgrade <revision>`. Take a backup first. Some migrations are lossy or have no clean downgrade. See [Upgrades and rollback](operations/upgrades-and-rollback.md).

## 4. systemd

The unit from [Installation](installation.md#8-install-the-systemd-unit) runs one worker and loads `/etc/docversion/.env`.

Operational commands:

```bash
sudo systemctl start docversion
sudo systemctl stop docversion
sudo systemctl restart docversion
sudo systemctl reload-or-restart docversion
sudo systemctl status docversion --no-pager
sudo journalctl -u docversion -f
```

Do not use `systemctl reload` expecting a graceful code reload; there is no reload signal handler. Restart the process.

### Resource limits

No limits are set by default. Consider adding memory and file-descriptor limits after observing normal usage:

```ini
LimitNOFILE=65535
MemoryMax=2G
```

Playwright Chromium is the largest memory consumer. A scrape run launches a browser and crawls up to 25 pages with concurrency 3. If memory is tight, install Chromium but expect OOM pressure during large scrapes, or run without it and accept HTTP-only fetching.

### Hardening

The unit can be hardened after confirming Playwright still works:

```ini
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/var/lib/docversion
```

`ProtectSystem=strict` makes `/opt/docversion` read-only, which is fine for normal operation but blocks in-place `pip install`. Temporarily relax it during releases, or install dependencies before restarting with the hardened unit. Chromium may need writable temporary directories; test scraping after enabling these options.

## 5. Nginx and TLS

The required proxy behavior:

- Preserve `Host`.
- Set `X-Forwarded-For` and `X-Forwarded-Proto`.
- Allow at least 360 seconds for `run-now`, which runs the pipeline inline.
- Allow request bodies large enough for source payloads; the API accepts JSON bodies only and snapshots are fetched server-side, so 2 MB is generous.

Run Uvicorn with:

```text
--proxy-headers --forwarded-allow-ips=127.0.0.1
```

Without these flags, rate limiting sees every request as `127.0.0.1`.

HSTS is emitted by the application when `environment` is not `development`. TLS termination must therefore be correct before production traffic.

### Custom domains

Each verified custom domain must reach the same API and preserve `Host`. Either add it to `server_name` or let a default server block catch it, then obtain a certificate. The application performs the tenant lookup; Nginx does not need per-tenant routing.

Certificate automation:

```bash
sudo certbot --nginx -d api.example.com -d docs.customer.example
sudo certbot renew --dry-run
```

Monitor expiry independently of certbot's timer.

## 6. Database deployment

### Local PostgreSQL

- Keep PostgreSQL on a private interface or Unix socket.
- Set `listen_addresses` and `pg_hba.conf` to allow only the application host.
- Run `pg_dump` nightly and test restores.
- Tune `shared_buffers`, `work_mem`, and connection limits for the host.
- The application opens up to `pool_size + max_overflow` connections per process. With one worker, the default is 15.

### Supabase

- Use the session pooler on `5432` for the API and migrations.
- Set `DOCVERSION_DATABASE_SSLMODE=require`.
- Account for pooler connection limits; lower `DOCVERSION_DATABASE_POOL_SIZE` if needed.
- Free projects can pause after inactivity. The heartbeat script exists for this reason; run it on a timer.
- Supabase backups depend on plan. Do not assume point-in-time recovery. Maintain external dumps.
- Do not expose the database password in CI logs or shell history.

Migration connections also consume pooler slots. Stop the API during migrations if the pooler limit is small.

## 7. Storage deployment

### Local disk

- Put `/var/lib/docversion/snapshots` on a backed-up volume with enough space for raw snapshots and screenshots.
- Snapshot references are absolute paths. A host move must preserve the path or rewrite the references.
- Back up the directory together with the database; a database restore without matching blobs leaves broken snapshot reads.
- `git-exports` is repopulatable from documents, but back it up if it is the only copy of git history.

### Cloudinary

- Use a dedicated cloud and credentials.
- Raw and image assets are uploaded as private; public document exports are uploaded as public raw assets under `git-exports/`.
- Rotating `DOCVERSION_CLOUDINARY_URL` without migrating assets breaks existing references.
- Cloudinary outages do not block database publishing, but snapshot writes fail the run.

## 8. LLM deployment

- Use one shared NVIDIA key per environment.
- Prefer the encrypted key form.
- The queue allows 10 calls per minute and one in flight per process. Since only one worker is supported, that is the effective global limit.
- `token_quota` is stored per organization and `0` means unlimited. There is no API to set it. Set quotas through a database operation if needed.
- LLM failures are retried once, then the run is marked failed after the snapshot has already been stored. Review the next run's baseline after any failure.
- A run with no key ends `success_skipped`; it does not retry later automatically.

## 9. Email deployment

Configure SMTP or email-dependent onboarding will not work:

- Verification email on registration.
- Password reset email.
- Invitation email is not sent at all; the invite endpoint returns the token in the response.

The SMTP client uses STARTTLS. Port 465 implicit TLS is not supported. Test with a real mailbox after deployment, including spam placement and link hostnames.

## 10. Monitoring

There are no metrics endpoints or traces. Minimum viable monitoring:

| Signal | Method |
|---|---|
| Process up | `systemctl is-active docversion` |
| API responding | `GET /` returns 200 with the app name |
| Database reachable | `scripts/db_heartbeat.sh` on a timer |
| Auth and data path | Synthetic login plus `GET /orgs/{id}/docs` |
| Disk space | Host agent; snapshots grow with every changed run |
| Certificate expiry | Host agent or external probe |
| LLM failures | Parse `run_logs` outcomes or application logs |
| Backup freshness | File timestamp and restore drill |

Do not use `GET /health`; it is broken. An external probe that depends on it will report a permanent outage.

Logs go to journald. The logging filter redacts NVIDIA keys, bearer tokens, and password-like fields, but not all secrets. Do not enable request-body logging.

## 11. Backup and retention

- Database dumps: `scripts/backup_db.sh`, custom format, despite the `.sql` suffix.
- Restore: `pg_restore`, not `psql`.
- Snapshot retention: code exists for 90 days, but only runs through the unavailable scheduler.
- Backup retention: 14 days by default via `BACKUP_RETENTION_DAYS`.
- Test a restore into a scratch database before relying on backups.

Details: [Backups and restore](operations/backups-and-restore.md).

## 12. Security checklist for deployment

- [ ] Production guard passes (strong JWT secret, secure cookies, Cloudinary URL if used).
- [ ] HTTPS terminates correctly and HSTS is present.
- [ ] Cookies are `Secure` and `SameSite=None` for cross-site frontends.
- [ ] CORS lists exact HTTPS origins, not `*`.
- [ ] Nginx passes `Host`, `X-Forwarded-For`, and `X-Forwarded-Proto`.
- [ ] Uvicorn trusts only the local proxy for forwarded headers.
- [ ] Database is not publicly reachable.
- [ ] NVIDIA and Cloudinary credentials are stored with restricted permissions.
- [ ] Logs do not contain secrets.
- [ ] Backups and snapshot blobs are encrypted at rest.
- [ ] One worker only.
- [ ] No scheduler unit is enabled.
- [ ] Public custom domains are verified and served over TLS.

Full review: [Security checklist](operations/security-checklist.md).

## 13. Known deployment blockers

| Blocker | Impact |
|---|---|
| No scheduler entrypoint | No periodic fetching, retention, or automatic runs |
| `/health` always 503 | Load balancers and uptime checks need a different probe |
| Invites cannot be completed | New users must register directly |
| Process-local locks and limits | Multiple workers/hosts unsafe |
| Inline `run-now` | Slow runs hold the request and proxy connection |
| No pagination | Large orgs return unbounded lists |
| No custom-domain API | Domains must be set in the database |
| No git-export API | Git mirroring must be enabled in the database |

See [Known limitations](known-limitations.md) for workarounds.
