# Sources API

**Audience:** API consumers
**Last verified:** 2026-11-04

Paths are rooted at `/orgs/{org_id}/sources`. Authenticated endpoints require an access cookie; unsafe methods require CSRF.

## `GET /orgs/{org_id}/sources`

Lists sources.

**Minimum role:** viewer
**Response:** `200`

```json
[
  {
    "id": 3,
    "org_id": 7,
    "name": "Pet Store API",
    "type": "openapi",
    "target_url": "https://petstore3.swagger.io/api/v3/openapi.json",
    "fetch_interval_seconds": 300,
    "css_scope_selector": null,
    "is_active": true,
    "created_at": "2026-11-04T09:00:00Z"
  }
]
```

Ordered by id descending. No pagination.

## `POST /orgs/{org_id}/sources`

Creates a source. Does not fetch it or create a document.

**Minimum role:** member
**CSRF:** required

**Body:**

```json
{
  "name": "Pet Store API",
  "type": "openapi",
  "target_url": "https://petstore3.swagger.io/api/v3/openapi.json",
  "fetch_interval_seconds": 300,
  "css_scope_selector": null
}
```

| Field | Type | Required | Rules |
|---|---|---|---|
| `name` | string | yes | 1-255 |
| `type` | string | yes | `openapi` or `scrape` |
| `target_url` | string | yes | `http://` or `https://`, max 2048, SSRF-validated |
| `fetch_interval_seconds` | integer | no | Default 300, minimum 300; not scheduled |
| `css_scope_selector` | string or null | no | Max 255 |

**Response:** `201` - `SourceOut`, same shape as the list item. `is_active` is always `true` on creation.

**Errors:**

| Status | Detail |
|---|---|
| `400` | `invalid or restricted target URL: ...` |
| `403` | Below member or invalid CSRF |
| `422` | Invalid type, interval, or body |

The URL cannot contain credentials and must resolve to a public address. Validation happens again at fetch time.

## `GET /orgs/{org_id}/sources/{source_id}`

**Minimum role:** viewer
**Response:** `200` - `SourceOut`.
**Errors:** `404 source not found` for a missing or cross-org source.

## `PATCH /orgs/{org_id}/sources/{source_id}`

Partially updates a source. `type` cannot be changed.

**Minimum role:** member
**CSRF:** required

**Body (all optional):**

```json
{
  "name": "Pet Store API v2",
  "target_url": "https://example.com/openapi-v2.json",
  "fetch_interval_seconds": 600,
  "css_scope_selector": "#main",
  "is_active": false
}
```

**Response:** `200` - updated `SourceOut`.

**Errors:**

| Status | Detail |
|---|---|
| `400` | Invalid or restricted target URL |
| `403` | Below member or invalid CSRF |
| `404` | Source not found |
| `422` | Invalid interval or field |

Changing `target_url` does not reset snapshots. The next run diffs the new target against the last snapshot from the old target.

## `DELETE /orgs/{org_id}/sources/{source_id}`

Deletes a source and its dependent data.

**Minimum role:** admin
**CSRF:** required

**Response:** `200`

```json
{"status": "deleted"}
```

Deletes, in order:

- Best-effort blob deletions for snapshots and screenshots.
- `doc_updates`, `diffs`, `snapshots`, `run_logs`.
- `docs` for the source.
- The source row.

**Errors:** `403` below admin; `404` not found.

Deletion is irreversible through the API.

## `POST /orgs/{org_id}/sources/{source_id}/run-now`

Triggers a pipeline run.

**Minimum role:** member
**CSRF:** required
**Rate limit:** 10/minute per organization path

**Body:** none

**Response:** `202`

```json
{"status": "enqueued", "source_id": "3"}
```

The `source_id` is a string in the response.

Important behavior:

- The pipeline runs inline before the response.
- Failures still return `202`; inspect run history.
- Inactive sources return `400 cannot trigger inactive source`.
- A missing or cross-org source returns `404 source not found`.
- A concurrent run in the same process writes a `skipped` run log and returns `202`.
- The lock is process-local; multiple workers are unsafe.

There is no run id in the response and no cancellation endpoint.

## `GET /orgs/{org_id}/sources/{source_id}/runs`

Lists run history.

**Minimum role:** viewer
**Response:** `200`

```json
[
  {
    "id": 42,
    "source_id": 3,
    "started_at": "2026-11-04T10:00:00Z",
    "finished_at": "2026-11-04T10:00:07Z",
    "outcome": "success",
    "error_message": null
  }
]
```

Ordered by `started_at` descending. No pagination. `outcome` values:

`running`, `success_initial_doc`, `success`, `success_no_change`, `success_trivial`, `success_skipped`, `success_quota_rejected`, `skipped`, `failed`.

**Errors:** `404 source not found`.

## `SourceOut`

| Field | Type | Notes |
|---|---|---|
| `id` | integer | |
| `org_id` | integer | |
| `name` | string | |
| `type` | string | `openapi` or `scrape` |
| `target_url` | string | Original validated URL |
| `fetch_interval_seconds` | integer | Stored; not scheduled |
| `css_scope_selector` | string or null | |
| `is_active` | boolean | |
| `created_at` | datetime | |

## Source types

### `openapi`

The adapter fetches JSON or YAML, canonicalizes it to compact JSON, hashes it, and diffs the parsed structures.

### `scrape`

The adapter crawls same-host pages (up to 25), normalizes content, optionally scopes to a CSS selector, and captures a screenshot when Playwright or Selenium is available. Select the engine with `DOCVERSION_HEADLESS_BROWSER` (`playwright` by default, or `selenium`).

The `webapp` adapter exists in code but is rejected by the `type` literal (`422`).

## Related

- [Sources user guide](../user-guide/sources.md)
- [Architecture](../architecture.md)
- [Known limitations](../known-limitations.md)
