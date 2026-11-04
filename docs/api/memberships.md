# Memberships API

**Audience:** API consumers
**Last verified:** 2026-11-04

Paths are rooted at `/orgs/{org_id}`. All authenticated endpoints require an access cookie; unsafe methods also require CSRF.

## `GET /orgs/{org_id}/memberships`

Lists members.

**Minimum role:** viewer
**CSRF:** no

**Response:** `200`

```json
[
  {
    "user_id": 1,
    "org_id": 7,
    "role": "owner",
    "email": "owner@example.com",
    "invited_at": "2026-11-04T10:00:00Z",
    "accepted_at": "2026-11-04T10:00:00Z"
  }
]
```

A non-member gets `403`. The list is not paginated.

## `POST /orgs/{org_id}/invites`

Creates a pending membership. **This flow is not usable for onboarding.**

**Minimum role:** admin
**CSRF:** required

**Body:**

```json
{
  "email": "new.user@example.com",
  "role": "member"
}
```

`role` is one of `owner`, `admin`, `member`, `viewer`; default `member`.

**Response:** `201`

```json
{
  "status": "invited",
  "token": "raw-invite-token"
}
```

If a membership already exists, the service returns success with an empty token:

```json
{"status": "invited", "token": ""}
```

Behavior:

- Unknown email: creates an inactive user with `password_hash = ""`.
- Existing user: reuses the account and adds a membership.
- Token expires after 24 hours.
- No email is sent.
- The inviter receives the raw token, not the invitee.

**Errors:**

| Status | Detail |
|---|---|
| `403` | Caller below admin, invalid CSRF, or `only owners and admins can invite users` |
| `422` | Invalid email or role |

Do not build a user-facing invitation flow on this endpoint. See [Organizations and roles](../user-guide/organizations-and-roles.md#6-invitations).

## `POST /orgs/{org_id}/invites/accept`

Accepts an invite token.

**Auth:** none (the token is the credential)
**CSRF:** required

**Body:**

```json
{"token": "raw-invite-token"}
```

**Response:** `200`

```json
{"status": "invite_accepted"}
```

Side effects:

- Sets `accepted_at`.
- Clears the invite token and expiry.
- Activates the user if the password hash is empty.

**Errors:**

| Status | Detail |
|---|---|
| `400` | `invalid or expired invite token` |
| `400` | `no pending invite found for user` |
| `403` | Invalid or missing CSRF |

Why it is unusable:

- An invited new user has no password.
- There is no set-password endpoint.
- Password reset does not verify the email, so the user still cannot log in.
- The token is not delivered to the invitee.

## `PATCH /orgs/{org_id}/memberships/{target_user_id}`

Changes a member's role.

**Minimum role:** admin
**CSRF:** required

**Body:**

```json
{"role": "admin"}
```

**Response:** `200`

```json
{
  "user_id": 2,
  "org_id": 7,
  "role": "admin",
  "email": "member@example.com",
  "invited_at": "2026-11-01T09:00:00Z",
  "accepted_at": "2026-11-01T09:00:00Z"
}
```

**Errors:**

| Status | Detail |
|---|---|
| `403` | Caller below admin, invalid CSRF, or service role error |
| `404` | `membership not found` |
| `422` | Invalid role |

### Privilege escalation warning

Any admin can assign `owner`, promote themselves, demote an owner, or remove an owner. The service checks only that the caller is at least admin. Treat `admin` as equivalent to `owner` until fixed.

## `DELETE /orgs/{org_id}/memberships/{target_user_id}`

Removes a membership.

**Minimum role:** admin
**CSRF:** required

**Response:** `200`

```json
{"status": "membership_removed"}
```

**Errors:**

| Status | Detail |
|---|---|
| `400` | `cannot remove the last owner` |
| `403` | Caller below admin, invalid CSRF, or service role error |

The last-owner guard only applies when the remover is an owner. An admin can remove the sole owner, leaving the organization ownerless.

Removal does not invalidate the target's access JWT, but subsequent organization requests fail with `403` because the membership is gone.

## Role reference

| Role | Level | Capabilities |
|---|---:|---|
| `viewer` | 1 | Read sources, runs, docs, history, diffs, members |
| `member` | 2 | Viewer plus create/update sources and run them |
| `admin` | 3 | Member plus delete sources, invite, change roles, remove members |
| `owner` | 4 | Everything, nominally protected |

There is no endpoint that requires `owner` specifically.

## Cross-tenant behavior

- A caller who is not a member of `{org_id}` gets `403` from the org dependency.
- A member using a `target_user_id` from another organization gets `404` or `400`, depending on the service path.
- Membership rows are keyed by `(user_id, org_id)`.
