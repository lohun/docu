# API errors

**Audience:** API consumers
**Last verified:** 2026-11-04

## Error shape

Most errors use FastAPI's default shape:

```json
{"detail": "source not found"}
```

Validation errors return `422` with a list:

```json
{
  "detail": [
    {
      "type": "missing",
      "loc": ["body", "target_url"],
      "msg": "Field required",
      "input": {}
    }
  ]
}
```

Rate-limit errors use slowapi's handler and generally look like:

```json
{"error": "Rate limit exceeded: 5 per 1 minute"}
```

Unhandled exceptions return `500`:

```json
{"detail": "internal server error"}
```

With `DOCVERSION_DEBUG=true`, the `500` body contains the exception string instead. Do not enable debug in production.

## Status codes

| Code | Meaning in this API |
|---|---|
| `200` | Success |
| `201` | Registration, source creation, or invitation created |
| `202` | Run accepted. The pipeline actually runs inline |
| `400` | Invalid or expired verification/reset token; inactive source; invalid source URL; invite misuse |
| `401` | Missing/invalid access token, invalid credentials, missing/invalid/reused refresh token, disabled user |
| `403` | Role too low; unverified email; disabled account; CSRF failure; protected admin operation refused |
| `404` | Object not found in the caller's organization, or a public domain/slug does not resolve |
| `409` | Email already registered |
| `422` | Request body or path validation failure |
| `429` | Rate limit exceeded |
| `500` | Unhandled server error; registration email send failure |
| `503` | Health check only; currently returned even when healthy |

## CSRF failures

All unsafe methods require a valid signed CSRF cookie and a matching `X-CSRF-Token` header. A missing, stale, or mismatched pair returns:

```json
{"detail": "invalid or missing CSRF token"}
```

This includes `POST /auth/register`, `POST /auth/login`, `POST /auth/logout`, and invite acceptance. Call `GET /auth/csrf` first and re-read the cookie after login, refresh, and logout, because those responses may rotate it.

A `403` on a request that looks valid is often a CSRF failure rather than an authorization failure. Check the body and the cookie/header pair.

## Authentication versus authorization

- `401` means the access token is absent, expired, revoked by `token_version`, or otherwise invalid. Refresh or log in.
- `403` with a role-related detail means the token is valid but the membership role is insufficient.
- `403` with `email not verified` or `account disabled` comes from login.
- `404` for a real object usually means it belongs to another organization. The API checks `org_id` in every scoped query and intentionally does not disclose cross-tenant existence.

## Common details by endpoint

| Detail | Endpoint | Cause |
|---|---|---|
| `email already registered` | `POST /auth/register` | Case-insensitive duplicate email |
| `invalid credentials` | `POST /auth/login` | Unknown email or wrong password |
| `email not verified` | `POST /auth/login` | `email_verified_at` is null |
| `account disabled` | `POST /auth/login` | `is_active` is false |
| `missing refresh token` | `POST /auth/refresh`, `POST /auth/logout` | No refresh cookie |
| `refresh token reuse detected; please log in again` | `POST /auth/refresh` | A rotated token was replayed; the family was revoked |
| `invalid or expired verification token` | `POST /auth/verify-email` | Missing, used, or expired token |
| `invalid or expired reset token` | `POST /auth/password-reset/confirm` | Missing, used, or expired token |
| `invalid or restricted target URL: ...` | Source create/update | SSRF guard rejected the URL |
| `cannot trigger inactive source` | `POST .../run-now` | `is_active` is false |
| `source not found` / `doc not found` / `diff not found` | Scoped reads | Wrong id or wrong organization |
| `docs domain not recognized` | Public `GET /docs/{slug}` | `Host` does not match a verified custom domain |
| `membership not found` | Membership update/delete | Target is not a member |
| `owner cannot be removed` (or similar) | Membership delete | Last-owner guard runs only when the remover is an owner; an admin can bypass it (defect) |

Exact membership error strings come from the service layer and can change; treat the status code and test behavior rather than matching prose.

## Run failures do not surface as HTTP errors

`POST /orgs/{org_id}/sources/{source_id}/run-now` returns `202` even when the pipeline fails. The exception is recorded in `run_logs.error_message` and the outcome becomes `failed`. Always poll:

```http
GET /orgs/{org_id}/sources/{source_id}/runs
```

The same applies to LLM quota rejection and skipped runs.

## Rate limits

| Endpoint | Limit |
|---|---|
| `POST /auth/login` | 5/minute per client |
| `POST /auth/password-reset/request` | 5/hour per client |
| `POST /orgs/{org_id}/sources/{source_id}/run-now` | 10/minute per organization path |
| `GET /docs/{doc_slug}` | 100/minute per client |

Limits are in memory per process. Behind Nginx, enable proxy-header handling or all clients share the proxy address.

## Debugging a failing request

1. Check the status and `detail`.
2. If `401`, refresh and retry once.
3. If `403`, determine whether it is CSRF or role. CSRF uses `invalid or missing CSRF token`; role errors name the required role.
4. If `404`, confirm the organization id and that the object belongs to it.
5. If `422`, read `loc` to find the failing field.
6. If `429`, wait for the window to reset; do not retry aggressively.
7. If `500`, check server logs. With `run-now`, also check run history, because pipeline failures are hidden behind `202`.
