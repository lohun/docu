# Documents and history

**Audience:** API consumers
**Last verified:** 2026-11-04

Documents are generated markdown, one per source in practice. The database is authoritative. Git and Cloudinary copies are secondary.

## 1. How documents are created

- Creating a source does **not** create a document.
- The first pipeline run creates one, using the source name as the title and a slugified source name.
- If the first run is skipped for lack of an LLM key, the document exists with empty content.
- A later run treats empty content as a first run and attempts initial generation again.

Slug uniqueness is per organization. Two sources with names that slugify to the same value can make the second document creation fail. See [Known limitations](../known-limitations.md).

## 2. List documents

```http
GET /orgs/{org_id}/docs
```

Viewer and above. Ordered by `updated_at` descending. No pagination.

Response item:

```json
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
```

`current_content_md` is the full document. Lists return full content, so large organizations produce large responses.

## 3. Get one document

```http
GET /orgs/{org_id}/docs/{doc_id}
```

Returns the same shape. A document from another organization returns `404`.

There is no create, update, delete, or restore endpoint for documents. Deletion happens only by deleting the source.

## 4. Version and timestamps

- `version` starts at `1` when the row is created.
- Initial publish increments it.
- Every published section update increments it.
- Rejected updates and skipped runs do not change it.
- `updated_at` changes on publish, not on rejected attempts.

Since a document can be created empty and later filled, version numbers are not a reliable count of "published content versions". Use `doc_updates` for history.

## 5. History

```http
GET /orgs/{org_id}/docs/{doc_id}/history
```

Viewer and above. Ordered by `created_at` descending. No pagination.

Response item:

```json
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
```

| Status | Meaning |
|---|---|
| `initial` | Full initial document. `section_key` is empty and `diff_id` is null |
| `published` | A section replacement applied to the document |
| `rejected` | A quota check blocked the LLM call. `section_key` and `new_content` are empty; invalid LLM output fails the run |

Rejected rows are audit records, not document versions. A quota rejection writes `section_key: ""`, `previous_content` as the full current document, and `new_content: ""`.

There is no API to revert to a history row. The content is available for manual recovery from the database.

## 6. Diffs

```http
GET /orgs/{org_id}/docs/{doc_id}/diffs/{diff_id}
```

Viewer and above. The diff must belong to the document's source and the caller's organization.

Response:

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
    "status": "published",
    "...": "..."
  }
}
```

`resulting_update` is null when no update row has the diff id, for example on a failed publish.

### OpenAPI payload

```json
{
  "format": "oasdiff",
  "change_count": 2,
  "changes": [
    {"type": "changed", "path": "/info/version", "old_value": "1.0", "new_value": "1.1"},
    {"type": "removed", "path": "/paths/~1old", "value": "..."}
  ]
}
```

Paths are JSON Pointer-like with `~1` for `/`. Values are truncated at 2,000 characters. The `format` value is historical; the implementation is a Python diff, not the `oasdiff` binary.

### Text payload

```json
{
  "format": "unified",
  "lines": ["--- previous", "+++ current", "@@ ..."],
  "change_ratio": 0.14
}
```

Trivial text diffs have `is_trivial: true` and do not receive an LLM update.

## 7. What the LLM may change

For incremental updates, the model returns:

- A `section_key` identifying one markdown heading.
- New content for that section.

The publisher:

- Replaces the body under the matching heading.
- Appends the section when the heading does not exist.
- Rejects output containing three or more `##` headings, to prevent whole-document replacement.
- Leaves the rest of the document untouched.

For the initial document, the model returns the full markdown, which is stored as-is.

There is no human approval step. A successful model response is published immediately.

## 8. Known content issues

- Sentinel responses such as `NO_CHANGE_NEEDED` and `REJECTED_UNSAFE_CONTENT` are not handled specially. They can be inserted as literal section content.
- Prompt-injection detection is advisory; a model can still be influenced by source content.
- A failed run leaves a snapshot that becomes the next baseline, which can hide a change.
- Token/quota errors and LLM errors can leave a `rejected` row or a `failed` run with no content change.

## 9. Git export

`git_export_enabled` is stored per document and defaults to `false`. No API changes it.

When enabled and the database publish succeeds:

- The markdown is written to `<git_export_base_dir>/<org_slug>/<doc_slug>.md`.
- The file is committed and optionally pushed if the organization's git settings and the process credentials allow it.
- Failures are logged and do not roll back the database publish.
- `last_git_export_commit` records the last successful commit.

There is no API to configure the repository, enable export, inspect status, or force a sync. It is a database/ops feature today.

## 10. Cloudinary mirror

When `DOCVERSION_CLOUDINARY_URL` is set, the exported markdown is also uploaded as a public raw asset:

```text
git-exports/<org_slug>/<doc_slug>.md
```

This happens after the database publish. A Cloudinary failure does not undo the publish.

## 11. Practical guidance

- Treat the database as the source of truth.
- Poll run history before assuming a document changed.
- Read `doc_updates` for an audit trail, including rejected attempts.
- Store backups before deleting sources.
- Do not rely on version numbers for content identity.
- Do not enable git export without monitoring its failures.
