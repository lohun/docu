# Security checklist

**Audience:** operators, reviewers
**Last verified:** 2026-11-04

This checklist covers the implemented system. Items marked **blocked** cannot be fully satisfied without a code change.

## Secrets and configuration

- [ ] Production guard passes: `DOCVERSION_ENVIRONMENT=production`.
- [ ] `DOCVERSION_JWT_SECRET_KEY` is random, at least 32 characters, and not the development default.
- [ ] The JWT secret is stored outside the repository and backed up securely.
- [ ] NVIDIA key uses `DOCVERSION_NVIDIA_API_KEY_ENCRYPTED` with a Fernet master key, or plaintext is accepted as a documented risk.
- [ ] `DOCVERSION_FERNET_MASTER_KEY` is backed up separately from the database.
- [ ] SMTP, Cloudinary, and database credentials use least-privilege accounts.
- [ ] `/etc/docversion/.env` is mode `640`, owned by `root:docversion`.
- [ ] No secrets appear in shell history, CI logs, or tickets.
- [ ] `DOCVERSION_DEBUG=false` in production.

## Transport and cookies

- [ ] HTTPS is enforced end to end.
- [ ] HSTS is present on production responses.
- [ ] `DOCVERSION_COOKIE_SECURE=true` or derived securely.
- [ ] `DOCVERSION_COOKIE_SAMESITE=none` for cross-site frontends; `lax` for same-site.
- [ ] Cookies are `HttpOnly` except the CSRF cookie.
- [ ] No tokens are stored in `localStorage`.
- [ ] TLS certificates are valid and renewal is monitored.
- [ ] Custom domains have certificates that cover them.

## CSRF and CORS

- [ ] Every unsafe request sends `X-CSRF-Token`.
- [ ] Clients re-read the CSRF cookie after login and refresh.
- [ ] `DOCVERSION_CORS_ORIGINS` lists exact HTTPS origins, never `*`.
- [ ] No untrusted origin is allow-listed.
- [ ] A proxy does not strip or rewrite the CSRF header or cookie.
- [ ] Public docs are read-only `GET`s and do not rely on cookies.

## Authentication and sessions

- [ ] Email verification is required for login.
- [ ] SMTP is configured and tested, or onboarding is controlled manually.
- [ ] Password reset emails are delivered and links point to the right frontend.
- [ ] Access tokens are short-lived (15 minutes by default).
- [ ] Refresh rotation and reuse detection are working.
- [ ] Password reset increments `token_version` and revokes refresh tokens.
- [ ] Logout clears auth cookies.
- [ ] No user can authenticate with the broken invite flow.
- [ ] MFA/SSO gaps are accepted as a documented risk.

## Authorization and tenancy

- [ ] Every new query filters by organization or joins through a scoped object.
- [ ] Cross-tenant ids return `404` or `403`, not data.
- [ ] Admin is treated as equivalent to owner until the escalation bug is fixed.
- [ ] Only trusted users have `admin` or `owner`.
- [ ] Membership changes are audited.
- [ ] There is no self-service org creation path to abuse.
- [ ] Public document resolution cannot be influenced by a rewritten `Host`.

## SSRF and outbound fetches

- [ ] Source URLs are public HTTP/HTTPS.
- [ ] Private, loopback, link-local, reserved, and multicast targets are rejected.
- [ ] DNS rebinding and redirect-to-private gaps are accepted as documented risks.
- [ ] Outbound egress is restricted at the network layer where possible.
- [ ] Scrape crawls are limited to same-host links.
- [ ] The 25-page cap and timeouts are acceptable for the host.

## LLM safety

- [ ] Prompt injection is treated as a content risk, not a solved problem.
- [ ] Source content is never executed as instructions.
- [ ] Sentinel outputs are monitored; they are not handled correctly.
- [ ] Generated documents are reviewed after suspicious source changes.
- [ ] Token quotas are set and reapplied monthly if cost control matters.
- [ ] NVIDIA usage is monitored externally.
- [ ] One worker only, so the LLM queue is effective.

## Data and storage

- [ ] Database is not publicly reachable; use a private network or pooler.
- [ ] Database TLS is required for managed providers.
- [ ] Database backups are encrypted, offsite, and restore-tested.
- [ ] Snapshot blobs are backed up or Cloudinary retention is confirmed.
- [ ] Snapshot and backup directories have restrictive permissions.
- [ ] Cloudinary assets are private where appropriate.
- [ ] Git export has no embedded credentials in the repository.
- [ ] Retention is understood to be unscheduled.

## API surface

- [ ] Rate limiting is enabled and sees real client IPs.
- [ ] Uvicorn trusts only the local proxy for forwarded headers.
- [ ] Security headers are present: `nosniff`, `DENY`, `no-referrer`, HSTS.
- [ ] `/docs` and `/openapi.json` exposure is acceptable, or disabled at the proxy.
- [ ] Error responses do not leak stack traces (`DEBUG=false`).
- [ ] Logs redact known secret patterns; request bodies are not logged.
- [ ] `/health` is not used as a security or availability signal; it is broken.
- [ ] No scheduler is exposed or assumed.
- [ ] No additional Uvicorn workers are running.

## Public documents

- [ ] Only intended organizations have `custom_domain_verified_at` set.
- [ ] No duplicate `custom_domain` rows.
- [ ] Nginx preserves `Host`.
- [ ] Public content contains no secrets or internal details.
- [ ] CDN caching is keyed by host and path.
- [ ] Rate limiting is effective behind the CDN/proxy.

## Operations

- [ ] systemd unit runs as an unprivileged user.
- [ ] `/opt/docversion` and `/etc/docversion` are not world-writable.
- [ ] The unit is hardened where compatible with Playwright.
- [ ] Host firewall allows only required ports.
- [ ] OS and Python dependencies are patched.
- [ ] Dependency sources are trusted.
- [ ] Backup and heartbeat timers are monitored.
- [ ] Incident runbook is accessible.
- [ ] The commit and Alembic revision are recorded for each release.
- [ ] Rollback requires a backup and a tested procedure.

## Known blockers to record as accepted risks

- [ ] Admin can promote to owner, demote owners, and remove the sole owner.
- [ ] Invites cannot be completed securely or functionally.
- [ ] `/health` always returns 503.
- [ ] SSRF redirect targets are not revalidated.
- [ ] LLM sentinel responses can corrupt document sections.
- [ ] Multiple workers/hosts are unsafe due to process-local locks and limits.
- [ ] No scheduler process, so retention and periodic runs do not happen.
- [ ] No MFA, SSO, API tokens, or session management UI.
- [ ] No pagination; large lists are unbounded.
- [ ] Backups do not include blobs, and the backup script logs the DB URL.

Link these to [Known limitations](../known-limitations.md) in the risk register.
