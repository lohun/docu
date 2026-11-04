# Authentication

**Audience:** API consumers, frontend developers
**Last verified:** 2026-11-04

`docu` uses email/password authentication with cookie-based sessions. Every browser or API client must handle CSRF.

## 1. Cookies at a glance

| Cookie | Path | HttpOnly | Lifetime | Purpose |
|---|---|---|---|---|
| `access_token` | `/` | yes | 15 minutes by default | HS256 JWT for API requests |
| `refresh_token` | `/auth` | yes | 30 days by default | Opaque token, rotated on refresh |
| `csrf_token` | `/` | no | 30 days by default | Signed double-submit value |

Because `refresh_token` is scoped to `/auth`, it is not sent to `/orgs/...` or `/docs/...`. The access cookie is sent to all paths.

Cookie flags derive from the environment. See [Configuration](../configuration.md#6-cookies-csrf-and-cors).

## 2. CSRF is mandatory

All unsafe methods (`POST`, `PUT`, `PATCH`, `DELETE`) require:

1. A valid signed `csrf_token` cookie.
2. An `X-CSRF-Token` header whose value exactly matches that cookie.

Bootstrap the cookie:

```bash
curl -sS -c cookies.txt http://127.0.0.1:8000/auth/csrf
```

Response:

```json
{
  "status": "csrf_token_issued",
  "csrf_token": "opaque-value.signature"
}
```

The same value is set as the `csrf_token` cookie. JavaScript can read it with `document.cookie`; native clients should read it from the cookie jar or the response body.

```bash
CSRF=$(awk '$6 == "csrf_token" {print $7}' cookies.txt)
```

The cookie is rotated on login, refresh, and `/auth/csrf`. **Re-read it after every login and refresh.** Reusing the old value produces `403 {"detail": "invalid or missing CSRF token"}`.

This requirement applies to registration and invite acceptance too, even though those endpoints do not require an authenticated user.

## 3. Registration

```http
POST /auth/register
Content-Type: application/json
X-CSRF-Token: <csrf>

{"email": "owner@example.com", "password": "at-least-8-characters"}
```

Rules:

- Email must be valid and is lowercased.
- Password length is 8 to 128 characters.
- Duplicate email returns `409`.
- Success returns `201`:
  ```json
  {
    "user": {"id": 1, "email": "owner@example.com"},
    "message": "verification email sent"
  }
  ```

The user is created **unverified** and cannot log in yet. Registration also creates an organization and makes the user its `owner`.

The response message is optimistic: if SMTP is not configured, the email is skipped and the raw verification token is not returned anywhere. In that case, use the development seeding procedure in [Getting started](../getting-started.md#7-create-a-verified-development-user), or configure SMTP before registering real users.

## 4. Email verification

The verification email contains:

```text
<frontend_url>/verify-email?token=<raw-token>
```

The frontend page extracts the token and calls:

```http
POST /auth/verify-email
Content-Type: application/json
X-CSRF-Token: <csrf>

{"token": "<raw-token>"}
```

Success:

```json
{"status": "verified"}
```

Failure: `400 invalid or expired verification token`. Tokens are single-use and expire after 24 hours. The backend does not serve the verification page.

## 5. Login

```bash
curl -sS -c cookies.txt http://127.0.0.1:8000/auth/csrf
CSRF=$(awk '$6 == "csrf_token" {print $7}' cookies.txt)

curl -sS -b cookies.txt -c cookies.txt \
  -H "X-CSRF-Token: $CSRF" \
  -H "Content-Type: application/json" \
  -d '{"email":"owner@example.com","password":"at-least-8-characters"}' \
  http://127.0.0.1:8000/auth/login
```

Success:

```json
{
  "user": {"id": 1, "email": "owner@example.com"},
  "organizations": [
    {"id": 1, "name": "owner", "slug": "owner"}
  ]
}
```

The response sets a new access cookie, refresh cookie, and CSRF cookie. Update the CSRF value before the next unsafe request.

Failure cases:

| Status | Detail | Meaning |
|---|---|---|
| `401` | `invalid credentials` | Unknown email or wrong password |
| `403` | `email not verified` | Verify first |
| `403` | `account disabled` | `is_active` is false |
| `429` | rate limit | 5 attempts per minute per client |

Login is rate-limited by client IP, not by email.

## 6. Authenticated requests

Send the cookie jar:

```bash
curl -sS -b cookies.txt http://127.0.0.1:8000/orgs/1/docs
```

Unsafe requests also need the current CSRF header:

```bash
CSRF=$(awk '$6 == "csrf_token" {print $7}' cookies.txt)
curl -sS -b cookies.txt -c cookies.txt \
  -H "X-CSRF-Token: $CSRF" \
  -H "Content-Type: application/json" \
  -d '{"name":"API","type":"openapi","target_url":"https://example.com/openapi.json"}' \
  http://127.0.0.1:8000/orgs/1/sources
```

The access token includes `sub`, `ver`, `iss`, `aud`, `iat`, and `exp`. The `ver` claim is compared with `users.token_version`; changing that column invalidates all outstanding access tokens.

## 7. Refresh

```bash
curl -sS -b cookies.txt -c cookies.txt \
  -X POST -H "X-CSRF-Token: $CSRF" \
  http://127.0.0.1:8000/auth/refresh
```

Refresh returns the same `LoginResponse` shape and new cookies. The old refresh token is revoked and a new one is issued in the same family.

Replay behavior: presenting an already-rotated token revokes the entire family and returns:

```json
{"detail": "refresh token reuse detected; please log in again"}
```

The client must log in again. A missing refresh cookie returns `401 missing refresh token`; an expired or unknown token returns `401 invalid or expired refresh token`.

Refresh and access tokens are rotated together. Re-read the CSRF cookie after refreshing.

## 8. Logout

```bash
curl -sS -b cookies.txt -c cookies.txt \
  -X POST -H "X-CSRF-Token: $CSRF" \
  http://127.0.0.1:8000/auth/logout
```

Logout revokes the presented refresh token if present and clears the access and refresh cookies. It does **not** clear the CSRF cookie. The response is `{"status": "logged_out"}` even when no refresh token was present.

Logging out one session does not revoke other sessions. There is no "log out all devices" endpoint; changing the password does revoke all refresh tokens.

## 9. Password reset

Request:

```http
POST /auth/password-reset/request
Content-Type: application/json
X-CSRF-Token: <csrf>

{"email": "owner@example.com"}
```

The response is always `{"status": "password_reset_email_sent"}` for a syntactically valid email, whether or not the account exists. This avoids account enumeration.

The email link is:

```text
<frontend_url>/reset-password?token=<raw-token>
```

Confirm:

```http
POST /auth/password-reset/confirm
Content-Type: application/json
X-CSRF-Token: <csrf>

{"token": "<raw-token>", "new_password": "new-at-least-8-characters"}
```

Success returns `{"status": "password_updated"}`. The reset:

- Replaces the password hash.
- Invalidates all access tokens by incrementing `token_version`.
- Deletes every refresh token for the user.
- Does **not** set `email_verified_at`, so a user who has never verified still cannot log in.

Reset tokens expire after 1 hour and are single-use. Requests are limited to 5 per hour per client IP.

## 10. Invitations (currently unusable)

Admins can call `POST /orgs/{org_id}/invites`, which returns a raw token:

```json
{"status": "invited", "token": "..."}
```

Do **not** build onboarding on this yet:

- No email is sent.
- The invited user is created inactive with an empty password hash.
- `POST /orgs/{org_id}/invites/accept` marks the invite accepted and activates the user, but the user still has no usable password.
- There is no set-password endpoint.
- Password reset does not mark the email verified, so login still fails.

Until this is fixed, onboard users by direct registration, or add them through a controlled administrative process. See [Known limitations](../known-limitations.md).

## 11. Frontend checklist

- Call `GET /auth/csrf` on load.
- Send cookies with `credentials: "include"`.
- Read `csrf_token` and send it as `X-CSRF-Token` on every unsafe request.
- Re-read the CSRF cookie after login, refresh, and any `/auth/csrf` call.
- On `401`, attempt one refresh, then redirect to login.
- On refresh reuse, clear local auth state and log in again.
- Use HTTPS in production; `SameSite=None` cookies require it.
- Do not store tokens in `localStorage`; the API uses `HttpOnly` cookies.
- Ensure the API origin is listed exactly in `DOCVERSION_CORS_ORIGINS`.

## 12. Security properties and limits

Implemented:

- Argon2 password hashing with a dummy verification for unknown emails.
- HS256 tokens validated for issuer, audience, and token version.
- Refresh token rotation with family replay detection.
- Hashed verification, reset, and invite tokens.
- CSRF via signed double-submit.
- Login and reset rate limiting.

Not implemented:

- MFA, SSO, device management, or per-session UI.
- Changing email or password while logged in; only reset.
- Account lockout beyond rate limiting.
- Revoking all sessions without a password reset.
