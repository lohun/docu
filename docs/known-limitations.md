# Known limitations

**Audience:** operators, users, contributors
**Last verified:** 2026-11-04

This page lists behavior that is missing, broken, or unsafe in the current implementation. It is not a roadmap. Docs describe the system as it exists; several items are blockers for production use.

## Severity summary

| # | Limitation | Severity |
|---|---|---|
| 1 | No scheduler process; periodic runs and retention never execute | High |
| 2 | `/health` always returns 503 | High |
| 3 | Invitations cannot be completed | High |
| 4 | Admins can seize ownership or remove the sole owner | High |
| 5 | Multi-worker or multi-host deployment corrupts locking and limits | High |
| 6 | Failed registration can strand an account with no resend path | High |
| 7 | LLM sentinel responses can corrupt documents | High |
| 8 | SSRF redirect targets are not revalidated | Medium |
| 9 | Quota resets to unlimited each month and has no admin UI | Medium |
| 10 | LLM prompts truncate documents and diffs | Medium |
| 11 | Failed pipeline runs can become the next diff baseline | Medium |
| 12 | `run-now` hides failures behind `202` | Medium |
| 13 | Doc creation is lazy and slug collisions fail | Medium |
| 14 | No pagination on list endpoints | Medium |
| 15 | Public custom domains cannot be configured through the API | Medium |
| 16 | No organization lifecycle management | Medium |
| 17 | `webapp` source type is implemented but unreachable | Low |
| 18 | Git export is unavailable through the API and best-effort | Low |
| 19 | Backup script leaks the database URL and omits blobs | Medium |
| 20 | Configuration has dead and duplicated settings | Low |
| 21 | Migration schema drift | Medium |
| 22 | No MFA, SSO, API tokens, or session management | Medium |
| 23 | Prompt-injection defenses are best-effort | Medium |
| 24 | No automated health, metrics, or alerting | Medium |

## 1. No scheduler process

**Symptom:** Sources run only when someone calls `POST /orgs/{org_id}/sources/{source_id}/run-now`. No periodic runs, no nightly retention, no scheduled git export.

**Cause:** `DocVersionScheduler` exists in `app/scheduler/scheduler.py` but `app.main` never starts it. There is no worker entrypoint, cron job, or systemd timer for it.

**Impact:** Documentation goes stale unless manually triggered. The 90-day snapshot/diff retention policy is not enforced. Databases and blob storage grow indefinitely.

**Workaround:** External cron or systemd timer calling the API, but this needs a valid session/CSRF flow and does not cover retention. Run `app/jobs/retention.py` manually if you build a safe wrapper.

**Fix direction:** Add a separate worker process with a durable lock or queue. See [Extending](development/extending.md#add-a-background-job).

## 2. `/health` always returns 503

**Symptom:**

```bash
curl -i http://127.0.0.1:8000/health
# HTTP/1.1 503 Service Unavailable
# {"detail":"database unavailable"}
```

**Cause:** `app/db.py::database_is_ready` calls `text(...)`, but `text` is not imported. The resulting `NameError` is caught by the route and converted to `503`.

**Impact:** Load balancers, systemd checks, and uptime monitors mark the service unhealthy even when it works. Tests mock `database_is_ready`, so the suite stays green.

**Workaround:** Use `scripts/db_heartbeat.sh`, which runs a real query, or monitor a known read endpoint. Do not use `/health` until fixed.

**Fix:** Import `text` from `sqlalchemy` in `app/db.py` and add an unmocked health test.

## 3. Invitations cannot be completed

**Symptom:** An admin invites a user, receives a raw token, and the invited person cannot log in.

**Cause:** Several gaps combine:

- The invite token is returned in the API response, not emailed.
- A new invitee is created with `password_hash=""` and `is_active=False`.
- Accepting the invite sets `is_active=True` but leaves the password empty.
- There is no set-password or accept-and-register endpoint.
- Login calls `verify_password` against the empty hash, which fails or raises.

**Impact:** Only pre-existing users with valid passwords and verified emails can join. New users cannot onboard through invitations.

**Workaround:** Create users through registration and have an operator add membership directly in the database, or reset the invitee's password through the reset flow if they control the email. Neither is a supported invite flow.

**Fix direction:** Email the token, add an accept-and-set-password flow, and mark the email verified only after token acceptance.

## 4. Admin can escalate to owner and remove the last owner

**Symptom:** An `admin` can `PATCH` their own membership to `owner`, demote owners, or `DELETE` the sole owner.

**Cause:** `update_membership_role` and `remove_membership` require `admin`, and the last-owner guard runs only when the acting user is an owner. Admin is treated as sufficient for ownership changes.

**Impact:** Privilege escalation and potential organization lockout. This is the most serious authorization defect.

**Workaround:** Treat `admin` as equivalent to `owner` for trust decisions. Limit admin grants. Audit membership changes. Keep a database-level recovery procedure.

**Fix direction:** Require `owner` for owner promotion/demotion and any owner removal; enforce at least one owner in the same transaction.

## 5. Multi-worker and multi-host deployment is unsafe

**Symptom:** Concurrent pipeline runs for the same source, rate limits that do not hold, duplicate LLM calls, or lock errors.

**Cause:** `get_source_lock` uses an in-process `asyncio.Lock`; `LLMQueue` and slowapi counters are process-local.

**Impact:** Running `uvicorn --workers 2+`, multiple containers, or multiple hosts breaks serialization. The supported topology is one worker on one host.

**Workaround:** One Uvicorn worker. Do not scale horizontally. Use an external queue or database advisory lock before scaling.

## 6. Failed registration can strand an account

**Symptom:** Registration returns `500 failed to send verification email`, and retrying returns `409 email already registered`.

**Cause:** `register_user` commits the user before `issue_verification`. If email sending fails, the user exists but the route returns 500. There is no resend-verification endpoint. With SMTP unconfigured, the email is skipped and the token is discarded.

**Impact:** The account is unusable and cannot be recovered through the API. In development, you must seed a verified user or query the database.

**Workaround:** Configure SMTP before allowing registrations. Seed verified users for development. Operators can clear the verification token or set `email_verified_at` directly.

**Fix direction:** Make registration transactional with email delivery, or add resend verification and a token-return development mode.

## 7. LLM sentinel responses can corrupt documents

**Symptom:** A document gains a section literally titled `NO_CHANGE_NEEDED` or `REJECTED_UNSAFE_CONTENT`, or a no-op replaces content.

**Cause:** The system prompt asks the model to return those sentinel `section_key` values with empty `new_content`, but `publish_to_db` does not special-case them. `apply_section_update` then appends the sentinel as a new section.

**Impact:** False sections in published docs and misleading audit rows.

**Workaround:** Review published docs after runs. Add a post-processing check before publishing.

**Fix direction:** Detect sentinels in `_generate_and_publish` and write a `rejected`/`noop` `DocUpdate` without changing `current_content_md`.

## 8. SSRF redirect targets are not revalidated

**Symptom:** A source URL that passes creation validation can redirect to `127.0.0.1`, a private network, or a metadata endpoint.

**Cause:** URL validation resolves and checks the initial host, and scrape-discovered links are checked. HTTP redirects followed by the client are not checked against the block list.

**Impact:** Server-side request forgery against internal services, depending on egress controls.

**Workaround:** Restrict outbound egress at the network/firewall level. Do not allow untrusted users to create sources. Use a proxy that filters redirects.

**Fix direction:** Disable automatic redirects and validate each `Location`, or use a transport with a connect-time IP check.

## 9. Quota resets to unlimited each month

**Symptom:** After the calendar month rolls over, an organization can make unlimited LLM calls again.

**Cause:** `get_period_usage` creates a new row for the new month with `token_quota=0`. `is_over_quota` treats `0` as unlimited. There is no endpoint to read or set quotas, and no unique constraint on `(org_id, period_start)`.

**Impact:** Cost control is not enforceable across months. Concurrent requests can create duplicate usage rows.

**Workaround:** Monitor NVIDIA usage externally. Set quotas directly in the database if you add an operations procedure, and add a unique index.

**Fix direction:** Define an explicit default quota, carry it forward, add an admin API, and enforce a unique constraint.

## 10. LLM prompts truncate context

**Symptom:** Updates miss sections or are based on incomplete source content for large inputs.

**Cause:** Initial generation receives `snapshot.normalized_excerpt`, which adapters cap at 2,048 characters; the client's later 10,000-character cap never sees more. Section updates truncate the current document to 6,000 characters and the diff JSON to 12,000.

**Impact:** Initial docs are generated from only the first 2 KB of source content, so large OpenAPI specs and pages produce incomplete documentation. Section updates may miss the relevant part of long documents. Truncation is silent.

**Workaround:** Keep documents and diffs small. Split sources. Review generated output.

**Fix direction:** Select relevant sections, chunk the document, or use a model context window with explicit budgeting and logging.

## 11. Failed runs can become the next baseline

**Symptom:** A run fails after persisting a snapshot; the next successful run compares against that partial snapshot and reports fewer changes than actually occurred.

**Cause:** `_persist_snapshot` runs before diffing, LLM generation, and publishing. A later exception leaves the snapshot committed.

**Impact:** Silent missed updates.

**Workaround:** Inspect `run_logs` and snapshots after failures. Delete the failed snapshot if it is not a valid baseline, carefully.

**Fix direction:** Persist snapshots only after successful processing, or mark snapshots as provisional and exclude them from baseline selection.

## 12. `run-now` hides failures

**Symptom:** `POST .../run-now` returns `202 {"status":"enqueued"}` even when the pipeline fails immediately.

**Cause:** The route calls `trigger_pipeline_run` inline and always returns 202. Exceptions are recorded in `run_logs`, not returned.

**Impact:** Clients believe a run started successfully. You must poll run history.

**Workaround:** Read `GET .../runs` and check `status`/`error`.

**Fix direction:** Return the run id and status, or actually enqueue work and expose a status endpoint.

## 13. Lazy doc creation and slug collisions

**Symptom:** Two sources with names that slugify identically (`My API` and `my-api`) cause a unique constraint failure on first run.

**Cause:** `Doc` is created lazily by `resolve_doc` during the pipeline, not when the source is created. The docstring claiming creation at source creation is stale. Slug is derived only from `source.name`.

**Impact:** The second source cannot publish. Users see a failed run with a database error.

**Workaround:** Use unique source names. Check existing doc slugs before creating a source.

**Fix direction:** Create the doc transactionally with the source and add a unique suffix or explicit slug field.

## 14. No pagination

**Symptom:** `GET /orgs/{org_id}/sources`, `/docs`, `/runs`, `/history`, and `/memberships` return all matching rows.

**Cause:** No `limit`, `offset`, or cursor parameters.

**Impact:** Large organizations produce slow responses and high memory use. There is no stable way to page.

**Workaround:** Keep datasets small. Filter in the client. Add a reverse proxy timeout.

**Fix direction:** Add cursor pagination with a stable sort key and a hard maximum.

## 15. Custom domains cannot be configured through the API

**Symptom:** You cannot mark a custom domain verified using the API. Public docs never resolve for your domain.

**Cause:** Public docs resolve `Host` against `organizations.custom_domain` and non-null `custom_domain_verified_at`. No route exposes these fields. `custom_domain` also has no unique constraint.

**Impact:** Public docs only work if you edit the database directly. Duplicate domains can resolve ambiguously.

**Workaround:** Set the columns directly in the database and ensure Nginx preserves `Host`. Verify uniqueness manually.

**Fix direction:** Add an admin-only domain verification flow and a unique index.

## 16. No organization lifecycle management

**Symptom:** You cannot create, rename, or delete an organization through the API.

**Cause:** Registration creates one organization from the email local part; no org CRUD routes exist.

**Impact:** Multi-tenant onboarding and cleanup require database access. Names can be duplicated or awkward.

**Workaround:** Create organizations directly in the database. Keep one org per deployment if possible.

## 17. `webapp` source type is unreachable

**Symptom:** `POST /sources` with `"type": "webapp"` returns `422`.

**Cause:** The adapter exists and `get_adapter` supports it, but `app/schemas/sources.py` allows only `openapi` and `scrape`.

**Impact:** A supported implementation cannot be used.

**Workaround:** Use `scrape` for web pages.

## 18. Git export is best-effort and not exposed

**Symptom:** No API sets `git_export_enabled`. Export failures do not affect the database publish.

**Cause:** `Doc.git_export_enabled` defaults to `false`; the pipeline catches `GitExportError` and logs it. No route updates the field.

**Impact:** Git export is effectively dormant unless enabled directly in the database. Failures are visible only in logs.

**Workaround:** Update the database and monitor logs. Ensure the export directory is writable and git credentials are configured.

**Fix direction:** Add an API, a status field, and alerting for repeated failures.

## 19. Backup script risks

**Symptom:** `scripts/backup_db.sh` prints the database URL, including a password, and creates custom-format archives with `.sql` names.

**Cause:** The script echoes `$DOCVERSION_DATABASE_URL` and runs `pg_dump -Fc`. It also `source`s the env file, which executes it as shell code.

**Impact:** Credentials can leak into terminal scrollback, CI logs, and tickets. Restoring with `psql` fails because the file is not plain SQL. A malicious env file runs arbitrary code.

**Workaround:** Run in a private terminal, redirect output, use `pg_restore`, and review the env file before sourcing. Prefer a script that parses only known variables.

**Fix direction:** Remove the echo, use a `.dump` suffix, and avoid shell-sourcing the env file.

## 20. Configuration dead ends and duplicates

**Symptom:** Changing `DOCVERSION_LLM_RATE_PER_MINUTE` or `DOCVERSION_SCRAPE_TIMEOUT_SECONDS` has no effect. Duplicate uppercase settings confuse operators.

**Cause:** `llm_rate_per_minute` and `scrape_timeout_seconds` are defined but unused; the queue default is 10 and the scrape timeout is hardcoded to 30. Legacy uppercase fields remain alongside lowercase fields.

**Impact:** Operators believe they have tuned behavior when they have not.

**Workaround:** Treat the environment reference as authoritative. The lowercase setting names are the effective ones.

## 21. Migration schema drift

**Symptom:** The migrated schema does not match the models exactly.

**Cause:** At head `0007`:

- `docs.source_id` lacks a foreign key.
- The docs `(org_id, updated_at)` index is missing.
- The snapshots index is ascending.
- `sources.doc_target_id` was removed by `0005`.
- `fe69f7664515` is a no-op.

**Impact:** Autogenerate produces unexpected operations. Database-level cascades differ from application behavior. Query performance may be worse.

**Workaround:** Review every autogenerated migration. Do not rely on FK cascade for `docs.source_id`; application code deletes docs explicitly.

## 22. No MFA, SSO, API tokens, or session management

**Symptom:** No second factor, SAML/OIDC, personal access tokens, session list, or remote logout.

**Cause:** Only password auth with access/refresh cookies is implemented.

**Impact:** Limited enterprise suitability and no way to revoke a single session. Password reset revokes all refresh tokens and increments `token_version`.

**Workaround:** Restrict access at the network layer and use strong unique passwords.

## 23. Prompt-injection defenses are best-effort

**Symptom:** A malicious source can attempt to influence generated documentation. The model is instructed to refuse, but enforcement is model-dependent.

**Cause:** Safety relies on system-prompt instructions and post-hoc validation; there is no deterministic content classifier.

**Impact:** Generated docs may contain unsafe or attacker-influenced text. Sentinel handling is broken (see #7).

**Workaround:** Treat generated docs as untrusted until reviewed. Restrict who can add sources. Monitor changes.

## 24. No automated health, metrics, or alerting

**Symptom:** No Prometheus metrics, no working health endpoint, no alert rules, no dead-letter queue.

**Cause:** Only logging and `run_logs` exist. `/health` is broken.

**Impact:** Failures are discovered by users or log inspection.

**Workaround:** Monitor `scripts/db_heartbeat.sh`, process liveness, disk space, and `run_logs` for repeated failures. Add external uptime checks on a real read endpoint.

## Also absent

- Email delivery for invites.
- Resend verification.
- Per-org custom domain UI.
- Pagination.
- Scheduler UI.
- Quota UI.
- Document creation API.
- Organization CRUD.
- Git export API.
- API tokens.
- MFA/SSO.
- Audit log UI (audit rows exist in the database).
- Soft delete.
- Full-text search.
- Webhooks.
- Multi-region or HA support.

## Reporting a limitation

If you find a defect not listed here, document:

1. What you expected.
2. What happened.
3. The exact endpoint or command.
4. Whether it affects data, security, or availability.
5. A workaround, if one exists.

Update this page and the [feature-status matrix](reference/feature-status.md) when behavior changes.
