# Organizations and roles

**Audience:** organization admins, API consumers
**Last verified:** 2026-11-04

## 1. Organization creation

Registration creates exactly one organization:

- `name` - the email local part.
- `slug` - a unique slug derived from the email local part.
- The registering user becomes `owner`.
- `accepted_at` is set immediately.

There is no endpoint to create, rename, or delete an organization. A user who needs a second organization must register another account.

The organization id is returned in the login response:

```json
{
  "organizations": [
    {"id": 7, "name": "acme", "slug": "acme"}
  ]
}
```

Use that id in `/orgs/{org_id}/...` paths.

## 2. Role hierarchy

```text
owner (4) > admin (3) > member (2) > viewer (1)
```

Checks are numerical: a higher role can perform every action of a lower role. There is no endpoint that requires `owner` specifically. Owner exists as the top rank and as the target of a last-owner guard on removal.

| Action | Viewer | Member | Admin | Owner |
|---|---:|---:|---:|---:|
| List sources and runs | yes | yes | yes | yes |
| Get a source | yes | yes | yes | yes |
| List documents and history | yes | yes | yes | yes |
| Read diffs | yes | yes | yes | yes |
| List members | yes | yes | yes | yes |
| Create a source | no | yes | yes | yes |
| Update a source | no | yes | yes | yes |
| Trigger a run | no | yes | yes | yes |
| Delete a source | no | no | yes | yes |
| Invite a member | no | no | yes | yes |
| Change a member's role | no | no | yes | yes |
| Remove a member | no | no | yes | yes |

Every authenticated member can read every source and document in the organization, including run failures and diffs. Roles do not provide per-source visibility.

## 3. List members

```http
GET /orgs/{org_id}/memberships
```

Response:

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

Viewer and above. There is no pagination.

## 4. Change a role

```http
PATCH /orgs/{org_id}/memberships/{target_user_id}
Content-Type: application/json
X-CSRF-Token: <csrf>

{"role": "admin"}
```

Admin and above. Returns the updated membership.

The target must already be a member. A missing target returns `404`. The service does not validate that the caller outranks the target.

### Known privilege escalation

Any admin can:

- Promote a member or viewer to `owner`.
- Promote themselves to `owner`.
- Demote an owner.
- Remove an owner, including the only owner, because the last-owner guard only runs when the remover is an owner.

This is a real authorization defect, not a documented policy. Until it is fixed:

- Treat `admin` as equivalent to `owner`.
- Do not grant `admin` to users who should not control the organization.
- Audit membership changes directly in `org_memberships`.

See [Known limitations](../known-limitations.md).

## 5. Remove a member

```http
DELETE /orgs/{org_id}/memberships/{target_user_id}
```

Admin and above. Returns:

```json
{"status": "membership_removed"}
```

Removing a membership removes that user's access to the organization immediately on the next request. Their access JWT remains cryptographically valid, but `get_current_org` no longer finds a membership. Their other organizations are unaffected.

The last-owner guard:

- If the remover is an owner and the target is the only owner, removal fails with `400 cannot remove the last owner`.
- If the remover is an admin, the guard is skipped, so an admin can remove the sole owner.
- A member can remove themselves if they are an admin; a non-admin cannot remove anyone.

There is no transfer-ownership endpoint.

## 6. Invitations

`POST /orgs/{org_id}/invites` (admin) creates a membership and returns a raw token:

```json
{"status": "invited", "token": "..."}
```

Behavior:

- Unknown email: creates an inactive user with an empty password hash.
- Existing user: adds a membership if one does not exist.
- Existing membership: returns success without a token.
- No email is sent.
- The token expires after 24 hours.

`POST /orgs/{org_id}/invites/accept` (no authentication, CSRF required) accepts a token:

```json
{"status": "invite_accepted"}
```

It sets `accepted_at`, clears the invite token, and activates the user if the password hash is empty.

This flow is not usable for onboarding:

- The invited user has no password and there is no set-password endpoint.
- The user remains unverified, and password reset does not verify the email.
- The token is returned to the inviter rather than delivered to the invitee.

Do not expose the invite endpoint to end users until it is fixed. Onboard through registration or a controlled administrative process.

## 7. Tenant isolation

The API resolves `org_id` from the path and checks membership before any handler runs. Scoped queries also filter by `org_id` or join through a scoped object.

- Non-member access to an organization returns `403`.
- A member using an object id from another organization typically gets `404`, not `403`.
- Public document reads are the exception: they resolve the organization from the `Host` header and require no membership.

The isolation depends on every new query including the organization scope. When extending the API, follow the existing pattern and add a cross-tenant test.

## 8. Organization-level settings

There is no settings API. The following are database fields:

| Field | Effect |
|---|---|
| `custom_domain` | Host used for public documents |
| `custom_domain_verified_at` | Must be non-null for public documents to resolve |
| `plan_tier` | Stored but not enforced anywhere |
| `slug` | Used in git export paths |

LLM quota is stored per monthly usage row, not on the organization. See [LLM usage and quotas](llm-usage-and-quotas.md).

## 9. Operational recommendations

- Keep exactly one owner and restrict admin grants.
- Review `org_memberships` for unexpected `owner` rows.
- Treat membership changes as security events.
- Do not rely on invitations.
- Use a unique organization per deployment or customer; there is no org-creation UI or API.
