# API reference

**Audience:** API consumers
**Last verified:** 2026-11-04

Base URL: your deployment origin, for example `https://api.example.com`.

Interactive schema: `GET /openapi.json` and Swagger UI at `/docs`.

## Conventions

- JSON request and response bodies, except the root and health routes.
- Authentication uses the `access_token` cookie. There is no `Authorization` header support.
- All unsafe methods require `X-CSRF-Token` matching the `csrf_token` cookie.
- Timestamps are ISO 8601 with timezone.
- Ids are integers.
- Lists are not paginated.
- Cross-organization objects return `404` inside an org the caller belongs to.
- Role checks are per endpoint; see [Organizations and roles](../user-guide/organizations-and-roles.md).

## Endpoint index

| Method | Path | Auth | Minimum role |
|---|---|---|---|
| GET | `/` | no | - |
| GET | `/health` | no | - |
| GET | `/auth/csrf` | no | - |
| POST | `/auth/register` | no | - |
| POST | `/auth/verify-email` | no | - |
| POST | `/auth/login` | no | - |
| POST | `/auth/refresh` | refresh cookie | - |
| POST | `/auth/password-reset/request` | no | - |
| POST | `/auth/password-reset/confirm` | no | - |
| POST | `/auth/logout` | refresh cookie (optional) | - |
| GET | `/orgs/{org_id}/memberships` | yes | viewer |
| POST | `/orgs/{org_id}/invites` | yes | admin |
| POST | `/orgs/{org_id}/invites/accept` | no | - |
| PATCH | `/orgs/{org_id}/memberships/{target_user_id}` | yes | admin |
| DELETE | `/orgs/{org_id}/memberships/{target_user_id}` | yes | admin |
| GET | `/orgs/{org_id}/sources` | yes | viewer |
| POST | `/orgs/{org_id}/sources` | yes | member |
| GET | `/orgs/{org_id}/sources/{source_id}` | yes | viewer |
| PATCH | `/orgs/{org_id}/sources/{source_id}` | yes | member |
| DELETE | `/orgs/{org_id}/sources/{source_id}` | yes | admin |
| POST | `/orgs/{org_id}/sources/{source_id}/run-now` | yes | member |
| GET | `/orgs/{org_id}/sources/{source_id}/runs` | yes | viewer |
| GET | `/orgs/{org_id}/docs` | yes | viewer |
| GET | `/orgs/{org_id}/docs/{doc_id}` | yes | viewer |
| GET | `/orgs/{org_id}/docs/{doc_id}/history` | yes | viewer |
| GET | `/orgs/{org_id}/docs/{doc_id}/diffs/{diff_id}` | yes | viewer |
| GET | `/docs/{doc_slug}` | no | public domain |

## Pages

| Page | Endpoints |
|---|---|
| [Auth API](auth.md) | `/auth/*` |
| [Memberships API](memberships.md) | `/orgs/{org_id}/memberships`, `/invites` |
| [Sources API](sources.md) | `/orgs/{org_id}/sources*` |
| [Documents API](documents.md) | `/orgs/{org_id}/docs*`, `/docs/{slug}` |
| [API errors](../reference/api-errors.md) | Status codes and error shapes |

## Authentication quick reference

```bash
# 1. Bootstrap CSRF.
curl -sS -c cookies.txt https://api.example.com/auth/csrf

# 2. Log in.
CSRF=$(awk '$6 == "csrf_token" {print $7}' cookies.txt)
curl -sS -b cookies.txt -c cookies.txt \
  -H "X-CSRF-Token: $CSRF" \
  -H "Content-Type: application/json" \
  -d '{"email":"owner@example.com","password":"..."}' \
  https://api.example.com/auth/login

# 3. Use the new CSRF value.
CSRF=$(awk '$6 == "csrf_token" {print $7}' cookies.txt)
curl -sS -b cookies.txt https://api.example.com/orgs/1/docs
```

## Root and health

### `GET /`

Returns the configured app name. Useful as a liveness probe.

```json
{"app": "docversion"}
```

### `GET /health`

Intended to report database readiness. It currently always returns `503` because `app/db.py` calls an unimported `text` symbol and the route converts every exception into `503`.

```json
{"detail": "database unavailable"}
```

Do not use it for monitoring. Use `scripts/db_heartbeat.sh` or a synthetic API request. See [Known limitations](../known-limitations.md).

## CSRF matrix

| Method | CSRF required |
|---|---|
| `GET` | no |
| `HEAD` | no |
| `OPTIONS` | no |
| `POST` | yes |
| `PUT` | no endpoints |
| `PATCH` | yes |
| `DELETE` | yes |

## Content types

Send `Content-Type: application/json` for bodies. The API does not accept form-encoded login or source payloads.

## Limits

| Endpoint | Limit | Key |
|---|---|---|
| `POST /auth/login` | 5/minute | client IP |
| `POST /auth/password-reset/request` | 5/hour | client IP |
| `POST /orgs/{org_id}/sources/{source_id}/run-now` | 10/minute | organization path |
| `GET /docs/{doc_slug}` | 100/minute | client IP |

All limits are in-memory per process.
