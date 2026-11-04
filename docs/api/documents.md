# Documents API

**Audience:** API consumers
**Last verified:** 2026-11-04

Authenticated paths are rooted at `/orgs/{org_id}/docs`. The public read is `/docs/{doc_slug}` and depends on the `Host` header.

## `GET /orgs/{org_id}/docs`

Lists documents.

**Minimum role:** viewer
**Response:** `200`

```json
[
  {
    "id": 5,
    "org_id": 7,
    "source_id": 3,
    "title": "Pet Store API",
    "slug": "pet-store-api",
    "current_content_md": "# Pet Store API\n...",
    "version": 4,
    "updated_at": "2026-11-04T10:05:00Z",
    "git_export_enabled": false
  }
]
```

Ordered by `updated_at` descending. Full markdown is included. No pagination.

## `GET /orgs/{org_id}/docs/{doc_id}`

**Minimum role:** viewer
**Response:** `200` - a single `DocOut`.
**Errors:** `404 doc not found` for a missing or cross-org document.

## `GET /orgs/{org_id}/docs/{doc_id}/history`

Returns the document's audit trail.

**Minimum role:** viewer
**Response:** `200`

```json
[
  {
    "id": 18,
    "source_id": 3,
    "diff_id": 12,
    "doc_id": 5,
    "section_key": "Endpoints",
    "previous_content": "## Endpoints\n...",
    "new_content": "## Endpoints\n...",
    "llm_model_used": "meta/llama-3.3-70b-instruct",
    "token_usage": 842,
    "status": "published",
    "created_at": "2026-11-04T10:05:00Z"
  }
]
```

Ordered by `created_at` descending. No pagination.

Statuses:

| Status | Meaning |
|---|---|
| `initial` | Full initial document; `section_key` empty, `diff_id` null |
| `published` | Section update applied |
| `rejected` | Quota rejection; no LLM call was made. Invalid LLM output fails the run instead |

**Errors:** `404 doc not found`.

There is no endpoint to restore a history row.

## `GET /orgs/{org_id}/docs/{doc_id}/diffs/{diff_id}`

Returns a diff and the update it produced, if any.

**Minimum role:** viewer
**Response:** `200`

```json
{
  "id": 12,
  "source_id": 3,
  "from_snapshot_id": 20,
  "to_snapshot_id": 21,
  "diff_type": "openapi",
  "diff_payload": {
    "format": "oasdiff",
    "change_count": 1,
    "changes": [
      {"type": "added", "path": "/paths/~1pets", "value": "..."}
    ]
  },
  "is_trivial": false,
  "created_at": "2026-11-04T10:04:00Z",
  "resulting_update": {
    "id": 18,
    "source_id": 3,
    "diff_id": 12,
    "doc_id": 5,
    "section_key": "Endpoints",
    "previous_content": "## Endpoints\n...",
    "new_content": "## Endpoints\n...",
    "llm_model_used": "meta/llama-3.3-70b-instruct",
    "token_usage": 842,
    "status": "published",
    "created_at": "2026-11-04T10:05:00Z"
  }
}
```

`from_snapshot_id` can be null. `resulting_update` can be null.

**Errors:**

| Status | Detail |
|---|---|
| `404` | `doc not found` |
| `404` | `diff not found` |

The diff is scoped by joining through the document's source and organization.

## `GET /docs/{doc_slug}`

Public document read, resolved by custom domain.

**Auth:** none
**CSRF:** no
**Rate limit:** 100/minute per client IP

**Request:**

```http
GET /docs/pet-store-api HTTP/1.1
Host: docs.customer.example
```

**Response:** `200` - the same `DocOut` shape, including full markdown.

**Errors:**

| Status | Detail |
|---|---|
| `404` | `docs domain not recognized` |
| `404` | `doc not found` |
| `429` | Rate limit exceeded |

Resolution requires:

- `Host` equals `organizations.custom_domain` exactly after port stripping and lowercasing.
- `custom_domain_verified_at` is non-null.
- The slug exists within that organization.

The API hostname does not serve public docs unless it is itself a verified organization domain. See [Public documents](../user-guide/public-docs.md).

## `DocOut`

| Field | Type | Notes |
|---|---|---|
| `id` | integer | |
| `org_id` | integer | |
| `source_id` | integer | Logical reference; no FK at head |
| `title` | string | |
| `slug` | string | Unique per organization |
| `current_content_md` | string | Full markdown |
| `version` | integer | Starts at 1; increments on publish |
| `updated_at` | datetime | Publish time |
| `git_export_enabled` | boolean | No API to change |

## `DocUpdateOut`

| Field | Type | Notes |
|---|---|---|
| `id` | integer | |
| `source_id` | integer | |
| `diff_id` | integer or null | Null for initial |
| `doc_id` | integer | |
| `section_key` | string | Empty for initial and quota rejection |
| `previous_content` | string or null | |
| `new_content` | string | |
| `llm_model_used` | string or null | |
| `token_usage` | integer or null | |
| `status` | string | `initial`, `published`, `rejected` |
| `created_at` | datetime | |

## `DiffViewOut`

| Field | Type | Notes |
|---|---|---|
| `id` | integer | |
| `source_id` | integer | |
| `from_snapshot_id` | integer or null | |
| `to_snapshot_id` | integer | |
| `diff_type` | string | `openapi` or `scrape` |
| `diff_payload` | object or null | Format depends on type |
| `is_trivial` | boolean | |
| `created_at` | datetime | |
| `resulting_update` | `DocUpdateOut` or null | |

## Document lifecycle

1. First run creates the document and generates initial content, or leaves it empty if no key.
2. A later run with an empty document retries initial generation.
3. A non-trivial change generates one section update.
4. Publishing increments `version` and appends `doc_updates`.
5. Deleting the source deletes the document and its history.

There is no create, edit, delete, restore, approve, or search endpoint for documents.

## Related

- [Documents and history](../user-guide/documents-and-history.md)
- [Public documents](../user-guide/public-docs.md)
- [Data model](../reference/data-model.md)
