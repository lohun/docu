# Operations runbook

**Audience:** on-call operators
**Last verified:** 2026-11-04

## 1. Service commands

```bash
sudo systemctl status docversion --no-pager
sudo systemctl restart docversion
sudo systemctl stop docversion
sudo journalctl -u docversion -f
sudo journalctl -u docversion --since "30 minutes ago" --no-pager
```

The service is a single Uvicorn process by design. Do not add workers.

## 2. Health checks

### Use these

```bash
# Liveness and app identity
curl -fsS https://api.example.com/

# Schema reachable
curl -fsS https://api.example.com/openapi.json >/dev/null && echo "api ok"

# Database reachable
sudo -u docversion env DOCVERSION_ENV_FILE=/etc/docversion/.env \
  bash /opt/docversion/scripts/db_heartbeat.sh

# Authenticated data path (use a real cookie jar)
curl -fsS -b cookies.txt https://api.example.com/orgs/1/docs >/dev/null && echo "data ok"
```

### Do not use

`GET /health` returns `503` even when the database is healthy. It is a known defect.

## 3. Routine checks

### Daily

- Service active.
- Root endpoint returns 200.
- Heartbeat succeeds.
- No repeated `failed` runs in the last 24 hours.
- Disk space for snapshots and backups.
- TLS certificate not near expiry.

### Weekly

- Review failed and skipped runs.
- Review quota rejections.
- Confirm the latest backup file exists and is non-zero.
- Check for unexpected `owner` or `admin` memberships.
- Review journald for secret-like strings or repeated 500s.

### Monthly

- Restore a backup into a scratch database.
- Test a manual source run end to end.
- Test public document resolution on a custom domain.
- Reapply LLM quotas if you use them; new months reset to unlimited.
- Review dependency and OS updates.

## 4. Manual source run

```bash
CSRF=$(awk '$6 == "csrf_token" {print $7}' cookies.txt)
curl -sS -b cookies.txt -c cookies.txt \
  -H "X-CSRF-Token: $CSRF" \
  -X POST \
  https://api.example.com/orgs/1/sources/3/run-now

sleep 5
curl -sS -b cookies.txt \
  https://api.example.com/orgs/1/sources/3/runs
```

Remember:

- The HTTP 202 does not mean success.
- The call blocks while the pipeline runs.
- Check the newest run outcome and `error_message`.

## 5. Common incidents

### Database unreachable

Symptoms: heartbeat fails; API returns 500s; logs show connection errors; Supabase project may be paused.

1. Check the heartbeat output.
2. Confirm the database host and port from `/etc/docversion/.env`.
3. Check Supabase project status and pooler limits.
4. Confirm `DOCVERSION_DATABASE_SSLMODE=require` for Supabase.
5. Restart the API only after the database is reachable.
6. If credentials rotated, update the env file and restart.

Do not delete snapshots or documents to "fix" a database outage.

### API returns 502/504 through Nginx

Likely a long `run-now` request or the API is down.

1. `systemctl status docversion`.
2. Check Nginx error log: `/var/log/nginx/error.log`.
3. Confirm `proxy_read_timeout` is at least 360 seconds.
4. Check whether a run is in progress.
5. Restart the API only if it is unresponsive.

A 504 does not necessarily mean the run failed; the pipeline may still be running in the process. Check run history after restart.

### Restart during a run

There is no graceful drain. Stopping the process can:

- Leave a `run_logs` row stuck at `running`.
- Leave a snapshot that becomes the next baseline.
- Abort before publishing.

After restart, inspect run history. Mark stale `running` rows as `failed` manually if needed:

```sql
UPDATE run_logs
SET outcome = 'failed',
    finished_at = now(),
    error_message = 'process restarted during run'
WHERE outcome = 'running'
  AND started_at < now() - interval '15 minutes';
```

Review the affected source and trigger a fresh run.

### LLM calls fail

Symptoms: run `failed`, error contains `LLM call failed`; or `success_skipped`.

1. `success_skipped` means no key. Check both key forms and the Fernet master key.
2. A decryption failure raises `KeyStoreError`; verify the ciphertext and master key pair.
3. For 401/403 from NVIDIA, rotate the key.
4. For 429, the shared key is rate-limited upstream. Wait; the queue already limits to 10/minute and retries once.
5. For invalid JSON responses, the run fails without retry. Re-run.
6. Check `run_logs.error_message` for the exact exception.

### Organization over quota

Symptom: `success_quota_rejected`, rejected `doc_updates`.

1. Inspect the current month row.
2. Raise `token_quota` or set it to `0` for unlimited.
3. Remember that a new month creates a new unlimited row.

```sql
SELECT org_id, period_start, tokens_used, call_count, token_quota
FROM org_llm_usage
ORDER BY period_start DESC, org_id
LIMIT 50;
```

### Source runs keep failing fetch

1. Confirm the URL is publicly reachable from the server.
2. Check DNS and redirects.
3. Confirm the target is not private, loopback, link-local, or reserved.
4. For scrape sources, check whether JavaScript rendering is required and whether Chromium is installed.
5. Check the site's rate limits and bot blocking.
6. Use `curl` from the service host as a first check.

### Snapshots fill the disk

1. Identify the largest directories:
   ```bash
   du -sh /var/lib/docversion/snapshots /var/lib/docversion/backups
   ```
2. Retention is not scheduled. Delete old snapshots only with a matching database plan; deleting blobs alone breaks snapshot reads.
3. The safe short-term action is to expand the volume or move snapshots to Cloudinary with a migration plan.
4. Do not delete the `snapshots` table rows without also deleting blobs, and vice versa.

### Certificate expired or renewal failing

```bash
sudo certbot renew --dry-run
sudo systemctl status certbot.timer
sudo journalctl -u certbot
```

Certbot's Nginx plugin must be able to reach the HTTP-01 challenge path. Check port 80 and DNS.

### Public documents return 404

1. Confirm the `Host` header reaching the app:
   ```bash
   curl -sS -H 'Host: docs.customer.example' http://127.0.0.1:8000/docs/pet-store-api
   ```
2. Confirm the organization row:
   ```sql
   SELECT id, slug, custom_domain, custom_domain_verified_at
   FROM organizations
   WHERE custom_domain = 'docs.customer.example';
   ```
3. Confirm Nginx preserves `Host`.
4. Confirm the certificate covers the domain.
5. Check for duplicate `custom_domain` rows.

### Every client is rate-limited

Likely Nginx is not passing the real client IP or Uvicorn is not trusting the proxy.

1. Confirm `--proxy-headers --forwarded-allow-ips=127.0.0.1`.
2. Confirm Nginx sets `X-Forwarded-For`.
3. Confirm the app sees a public peer or a private proxy peer with a forwarded header.
4. Restart after changing the unit.

### Login fails with 403

Distinguish:

- `email not verified`: complete verification or seed a verified user.
- `account disabled`: check `users.is_active`.
- `invalid or missing CSRF token`: re-bootstrap and re-read the cookie after login.
- `role ... insufficient`: authorization, not authentication.

### Invited user cannot log in

Expected. The invite flow is incomplete. Onboard by registration or a controlled admin process.

### API 500s after enabling debug

Debug is not the cause; read the response detail and logs. Turn debug off after diagnosis. SQL echo may expose parameters.

## 6. Logs

```bash
sudo journalctl -u docversion --since today --no-pager
sudo journalctl -u docversion -p err --no-pager
```

The logging filter redacts `nvapi-*`, bearer tokens, and password-like fields. It does not guarantee that every secret is removed. Do not enable request-body logging. Treat logs as sensitive.

## 7. Configuration changes

1. Edit `/etc/docversion/.env` as root.
2. Restart the service.
3. Check startup logs for production validation failures.
4. Run the health checks above.
5. For security changes, use the [Security checklist](security-checklist.md).

## 8. Escalation checklist

Collect before escalating:

- Commit and Alembic revision.
- Recent `journalctl` lines around the failure.
- Run outcome and `error_message`.
- Whether the failure is reproducible with `run-now`.
- Database heartbeat result.
- Disk and memory usage.
- Recent configuration or dependency changes.

## 9. Related

- [Backups and restore](backups-and-restore.md)
- [Upgrades and rollback](upgrades-and-rollback.md)
- [Troubleshooting](troubleshooting.md)
- [Known limitations](../known-limitations.md)
