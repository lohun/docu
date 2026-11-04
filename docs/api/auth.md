# Auth API

**Audience:** API consumers
**Last verified:** 2026-11-04

All paths are relative to the deployment origin. Every unsafe method requires a valid CSRF cookie and `X-CSRF-Token` header. Authentication itself uses cookies; there is no bearer-token scheme.

## `GET /auth/csrf`

Issues a signed CSRF value in the body and in the `csrf_token` cookie.

**Auth:** none
**CSRF:** not required
**Response:** `200`

```json
{
  "status": "csrf_token_issued",
  "csrf_token": "random.signature"
}
```

Set-Cookie:

```text
csrf_token=random.signature; Path=/; SameSite=Lax; HttpOnly=false
```

The exact `Secure`/`SameSite` flags depend on configuration.

## `POST /auth/register`

Creates an unverified user and a personal organization.

**Auth:** none
**CSRF:** required
**Body:**

```json
{
  "email": "owner@example.com",
  "password": "at-least-8-characters"
}
```

| Field | Type | Rules |
|---|---|---|
| `email` | string | Valid email, max 255, lowercased |
| `password` | string | 8-128 characters |

**Response:** `201`

```json
{
  "user": {"id": 1, "email": "owner@example.com"},
  "message": "verification email sent"
}
```

**Errors:**

| Status | Detail |
|---|---|
| `403` | Invalid or missing CSRF |
| `409` | `email already registered` |
| `422` | Validation failure |
| `500` | `failed to send verification email` |

Behavior notes:

- The user is created even before verification.
- The organization name and slug derive from the email local part.
- The user is the organization's `owner`.
- If SMTP is not configured, the email is skipped but the response still says it was sent. The raw token is not returned.
- There is no resend-verification endpoint.

## `POST /auth/verify-email`

Marks a user verified using the token from the email link.

**Auth:** none
**CSRF:** required
**Body:**

```json
{"token": "raw-token"}
```

**Response:** `200`

```json
{"status": "verified"}
```

**Errors:**

| Status | Detail |
|---|---|
| `400` | `invalid or expired verification token` |
| `403` | Invalid or missing CSRF |
| `422` | Missing token |

Tokens are single-use and expire after 24 hours. On success, the token hash and expiry are cleared.

## `POST /auth/login`

Authenticates a verified user and sets session cookies.

**Auth:** none
**CSRF:** required
**Rate limit:** 5/minute per client IP
**Body:**

```json
{
  "email": "owner@example.com",
  "password": "at-least-8-characters"
}
```

**Response:** `200`

```json
{
  "user": {"id": 1, "email": "owner@example.com"},
  "organizations": [
    {"id": 7, "name": "owner", "slug": "owner"}
  ]
}
```

Set-Cookie:

- `access_token` - path `/`, HttpOnly, 15 minutes.
- `refresh_token` - path `/auth`, HttpOnly, 30 days.
- `csrf_token` - path `/`, readable, 30 days; **rotated**, so re-read it.

**Errors:**

| Status | Detail |
|---|---|
| `401` | `invalid credentials` |
| `403` | `email not verified` |
| `403` | `account disabled` |
| `403` | Invalid or missing CSRF |
| `429` | Rate limit exceeded |

Login requires an existing organization membership because the query joins memberships and organizations. A user whose only organization was removed cannot log in.

## `POST /auth/refresh`

Rotates the refresh token and issues a new access token.

**Auth:** `refresh_token` cookie
**CSRF:** required
**Body:** none

**Response:** `200` - same shape as login.

**Errors:**

| Status | Detail |
|---|---|
| `401` | `missing refresh token` |
| `401` | `invalid or expired refresh token` |
| `401` | `refresh token reuse detected; please log in again` |
| `401` | `user not found or disabled` |
| `403` | Invalid or missing CSRF |

Reuse detection revokes the whole refresh family and clears both auth cookies. A successful refresh rotates the CSRF cookie; re-read it.

## `POST /auth/password-reset/request`

Requests a reset email. The response does not reveal whether the account exists.

**Auth:** none
**CSRF:** required
**Rate limit:** 5/hour per client IP
**Body:**

```json
{"email": "owner@example.com"}
```

**Response:** `200`

```json
{"status": "password_reset_email_sent"}
```

If SMTP is disabled, the email is skipped. There is no endpoint to retrieve the token.

## `POST /auth/password-reset/confirm`

Sets a new password from a reset token.

**Auth:** none
**CSRF:** required
**Body:**

```json
{
  "token": "raw-token",
  "new_password": "new-at-least-8-characters"
}
```

**Response:** `200`

```json
{"status": "password_updated"}
```

**Errors:**

| Status | Detail |
|---|---|
| `400` | `invalid or expired reset token` |
| `403` | Invalid or missing CSRF |
| `422` | Password shorter than 8 or missing fields |

Side effects:

- Increments `users.token_version`, invalidating all access tokens.
- Deletes all refresh tokens for the user.
- Does not verify the email address.
- Does not log the user in.

Tokens expire after 1 hour and are single-use.

## `POST /auth/logout`

Revokes the presented refresh token and clears auth cookies.

**Auth:** refresh cookie optional
**CSRF:** required
**Body:** none

**Response:** `200`

```json
{"status": "logged_out"}
```

Clears `access_token` and `refresh_token`. Does not clear `csrf_token` and does not revoke other sessions. Returns success even without a refresh cookie.

## Cookie summary

| Cookie | Path | HttpOnly | Default lifetime | Notes |
|---|---|---|---|---|
| `access_token` | `/` | yes | 15 min | HS256 JWT |
| `refresh_token` | `/auth` | yes | 30 days | Opaque, rotated |
| `csrf_token` | `/` | no | 30 days | Signed double-submit |

Production cookies are `Secure` and `SameSite=None`; development cookies are not secure and use `Lax`.

## Client sequence

```text
GET /auth/csrf
POST /auth/login          (CSRF, rotate CSRF)
GET /orgs/...             (access cookie)
POST /auth/refresh        (CSRF, rotate CSRF and refresh)
POST /auth/logout         (CSRF)
```

On `401`, try one refresh. On refresh reuse, clear state and log in again.
