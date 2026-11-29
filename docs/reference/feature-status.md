# Feature status

**Audience:** everyone
**Last verified:** 2026-11-04

Status definitions:

- **Available** - implemented and reachable through the documented API or a supported script.
- **Partial** - some code exists, but a required step is missing, manual, or unreliable.
- **Not yet available** - no implementation, despite any design-document description.
- **Broken** - implemented but does not work as advertised.

## Authentication and accounts

| Feature | Status | Notes |
|---|---|---|
| Email/password registration | Available | Creates a personal organization and owner membership |
| Email verification | Partial | Requires SMTP; without it the token is discarded |
| Login with cookies | Available | Access JWT + refresh token |
| Refresh rotation and replay detection | Available | Reuse revokes the token family |
| Logout | Available | Revokes the presented refresh token |
| Password reset request/confirm | Partial | Requires SMTP; token delivery is external |
| Change password while logged in | Not yet available | Only the reset flow exists |
| Change email | Not yet available | |
| Account deletion | Not yet available | |
| Invite a member | Broken | Returns a token, sends no email, and has no set-password endpoint |
| Accept an invite | Broken | Requires a password the invited user cannot set |
| SSO / OIDC | Not yet available | |
| MFA | Not yet available | |
| API tokens / PATs | Not yet available | Cookie auth only |
| Session listing/revocation UI | Not yet available | Refresh rows exist in the database |

## Organizations and authorization

| Feature | Status | Notes |
|---|---|---|
| Personal organization on registration | Available | Slug from email local part |
| Create additional organizations | Not yet available | No endpoint |
| List memberships | Available | Viewer and above |
| Invite/change/remove members | Partial | Invite is broken; role changes work |
| Role hierarchy | Available | owner > admin > member > viewer |
| Owner protection | Broken | Admin can promote to owner and modify owners |
| Organization settings endpoint | Not yet available | No plan-tier or settings API |
| Custom domain management | Not yet available | Database-only fields |
| Per-org LLM key | Not yet available | Shared platform key only |
| Org deletion | Not yet available | |

## Sources and runs

| Feature | Status | Notes |
|---|---|---|
| List/create/get/update/delete sources | Available | |
| OpenAPI source | Available | JSON and YAML |
| Web page source | Available | Playwright or Selenium, with HTTP fallback |
| Webapp adapter | Partial | Exists in code, not accepted by the API |
| CSS scope selector | Available | Scrape sources only |
| SSRF protection | Partial | Redirect targets are not revalidated |
| Manual run-now | Available | Runs inline, returns 202 |
| Fetch interval field | Available | Stored; nothing schedules it |
| Periodic runs | Not yet available | No scheduler entrypoint |
| Run history | Available | No pagination |
| Run cancellation | Not yet available | |
| Run error details | Available | `run_logs.error_message` |
| Run-now error response | Partial | Always 202; failures appear only in run history |
| Overlap protection | Partial | Process-local lock only |

## Change detection and publishing

| Feature | Status | Notes |
|---|---|---|
| Snapshot capture | Available | Raw bytes plus optional screenshot |
| Content hashing | Available | SHA-256 of normalized content |
| OpenAPI structured diff | Available | Custom recursive JSON diff, labeled `oasdiff` |
| Text diff | Available | Unified diff with ratio |
| Trivial change filtering | Available | 2% threshold or whitespace-only |
| Initial document generation | Available | Requires an LLM key |
| Section-only LLM update | Available | Rejects multi-heading output |
| Prompt-injection labeling | Available | Not a complete defense |
| Append-only audit rows | Available | `doc_updates` |
| Manual document editing | Not yet available | No endpoint |
| Human approval | Not yet available | Changes publish automatically |
| LLM sentinel handling | Broken | `NO_CHANGE_NEEDED` and `REJECTED_UNSAFE_CONTENT` are treated as content |
| Retry of failed runs | Not yet available | Manual re-run only |
| Rollback a document version | Not yet available | History is readable, not restorable through the API |

## Documents

| Feature | Status | Notes |
|---|---|---|
| List/get documents | Available | No pagination |
| Document history | Available | `doc_updates` rows |
| Diff lookup by id | Available | Scoped by document and organization through a join |
| Public document by custom domain | Available | Requires a verified organization domain |
| Public document by slug on the API host | Not yet available | Path alone does not resolve a tenant |
| Custom domain API | Not yet available | Set in the database |
| Delete a document | Not yet available | Deleting the source cascades |
| Git export | Partial | Per-doc flag; no API; best-effort |
| Cloudinary mirror | Partial | Requires config; failure does not block publish |
| Document search | Not yet available | |

## LLM and quotas

| Feature | Status | Notes |
|---|---|---|
| NVIDIA NIM client | Available | OpenAI-compatible |
| Plaintext or encrypted key | Available | Fernet for the encrypted form |
| Per-org token metering | Available | `org_llm_usage` |
| Per-org quota enforcement | Partial | `0` means unlimited; no API to set quotas |
| Quota rejection audit | Available | `rejected` `doc_updates` row |
| Shared rate limit | Partial | Process-local, fixed at 10/min, ignores config |
| Multiple LLM keys / routing | Not yet available | |

## Storage and operations

| Feature | Status | Notes |
|---|---|---|
| Local snapshot storage | Available | Absolute path references |
| Cloudinary snapshot storage | Available | Private raw/image assets |
| Snapshot/diff retention | Partial | 90-day function exists; no scheduler |
| Database backup script | Available | Custom format, `.sql` extension |
| Restore procedure | Available | Manual, `pg_restore` |
| DB heartbeat script | Available | Workaround for broken health |
| Health endpoint | Broken | Always 503 due to `NameError` |
| Metrics / tracing | Not yet available | Logs only |
| Scheduler process | Not yet available | Class only |
| Multi-worker safety | Not yet available | Process-local state |
| Docker/Compose manifests | Not yet available | Bare metal only |
| CI/CD configuration | Not yet available | Repository-only workflows, if any |
| Pagination | Not yet available | All lists are unbounded |
| Rate limiting | Partial | In-memory, per process |
| Frontend | Not yet available | API-first |

## Summary

Safe to rely on today:

- Single-process API deployment.
- Registration, login, refresh, logout with SMTP configured.
- Source CRUD and manual runs.
- OpenAPI and scrape pipelines with an LLM key.
- Document reads, history, diffs, and custom-domain public reads.
- Local or Cloudinary snapshot storage.
- Manual backups.

Do not rely on today:

- The scheduler, periodic runs, or automated retention.
- Invitations.
- The health endpoint.
- Multiple workers or hosts.
- API-configured custom domains or git export.
- Pagination.
- Admin role boundaries.

Workarounds and symptoms are in [Known limitations](../known-limitations.md).
