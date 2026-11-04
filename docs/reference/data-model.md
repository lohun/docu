# Data model

**Audience:** developers, operators
**Last verified:** 2026-11-04 against the SQLAlchemy models and Alembic head `0007`

PostgreSQL is the source of truth. Blob storage holds only raw snapshot bytes and screenshots; document content and audit history are in the database.

## 1. Conventions

- Integer identity primary keys, except `org_memberships`, which uses a composite key.
- `timestamptz` columns with server-side `now()` defaults.
- No soft deletes. Deletes cascade or null references according to the foreign keys.
- JSONB is used for `diffs.diff_payload`.
- Role, status, outcome, and type columns are free-form strings at the database level; validation lives in the application.
- The schema is managed by Alembic. There is no `create_all()` on startup.

## 2. Tables

### `organizations`

| Column | Type | Notes |
|---|---|---|
| `id` | integer identity PK | |
| `name` | varchar(255) | |
| `slug` | varchar(255) unique | Derived from the registering email's local part |
| `created_at` | timestamptz | |
| `plan_tier` | varchar(50) | Default `free`; not enforced |
| `custom_domain` | varchar(255) nullable | Used for public-doc resolution |
| `custom_domain_verified_at` | timestamptz nullable | Must be set for public reads |

### `users`

| Column | Type | Notes |
|---|---|---|
| `id` | integer identity PK | |
| `email` | varchar(255) unique | Stored lowercased by the application |
| `password_hash` | varchar(255) | Argon2 |
| `token_version` | integer | Default 1; bound to the JWT `ver` claim |
| `created_at` | timestamptz | |
| `is_active` | boolean | Default true; inactive users cannot log in |
| `email_verified_at` | timestamptz nullable | Required for login |
| `email_verification_token_hash` | varchar(255) nullable | SHA-256 of the raw token |
| `email_verification_token_expires_at` | timestamptz nullable | 24 hours |
| `password_reset_token_hash` | varchar(255) nullable | SHA-256 |
| `password_reset_token_expires_at` | timestamptz nullable | 1 hour |
| `invite_token_hash` | varchar(255) nullable | SHA-256 |
| `invite_token_expires_at` | timestamptz nullable | 24 hours |
| `invited_to_org_id` | integer nullable | FK `organizations.id`, `ON DELETE SET NULL` |

### `org_memberships`

| Column | Type | Notes |
|---|---|---|
| `user_id` | integer PK, FK `users.id` CASCADE | |
| `org_id` | integer PK, FK `organizations.id` CASCADE | |
| `role` | varchar(20) | `owner`, `admin`, `member`, `viewer` |
| `invited_at` | timestamptz | |
| `accepted_at` | timestamptz nullable | |

The composite primary key prevents duplicate membership rows.

### `refresh_tokens`

| Column | Type | Notes |
|---|---|---|
| `id` | integer identity PK | |
| `user_id` | integer FK `users.id` CASCADE | |
| `family_id` | varchar(64), indexed | Shared by all rotations of one login |
| `token_hash` | varchar(255) | SHA-256 of the opaque token |
| `expires_at` | timestamptz | |
| `revoked_at` | timestamptz nullable | Set on rotation, logout, replay, or reset |

### `sources`

| Column | Type | Notes |
|---|---|---|
| `id` | integer identity PK | |
| `org_id` | integer FK `organizations.id` CASCADE | |
| `name` | varchar(255) | |
| `type` | varchar(20) | API accepts `openapi` or `scrape` |
| `target_url` | varchar(2048) | Validated for SSRF at write and fetch time |
| `fetch_interval_seconds` | integer | Default 300; minimum enforced by schema |
| `css_scope_selector` | varchar(255) nullable | Scrape only |
| `is_active` | boolean | Default true |
| `created_at` | timestamptz | |

### `snapshots`

| Column | Type | Notes |
|---|---|---|
| `id` | integer identity PK | |
| `source_id` | integer FK `sources.id` CASCADE | |
| `content_hash` | varchar(64) | SHA-256 hex |
| `normalized_excerpt` | text nullable | Truncated preview |
| `fetched_at` | timestamptz | |
| `raw_storage_ref` | varchar(512) | Absolute path or Cloudinary public ID |
| `screenshot_storage_ref` | varchar(512) nullable | Added by `0007` |

Index: `ix_snapshots_source_id_fetched_at` on `(source_id, fetched_at)` ascending. The original design intended descending.

### `diffs`

| Column | Type | Notes |
|---|---|---|
| `id` | integer identity PK | |
| `source_id` | integer FK `sources.id` CASCADE | |
| `from_snapshot_id` | integer FK `snapshots.id` SET NULL | Null on first comparison |
| `to_snapshot_id` | integer FK `snapshots.id` CASCADE | |
| `diff_type` | varchar(20) | `openapi` or `scrape` |
| `diff_payload` | JSONB nullable | Structured changes or unified diff |
| `is_trivial` | boolean | Default false |
| `created_at` | timestamptz | |

### `docs`

| Column | Type | Notes |
|---|---|---|
| `id` | integer identity PK | |
| `org_id` | integer FK `organizations.id` CASCADE | |
| `source_id` | integer, **no FK at head** | `dda4699585d1` dropped the FK |
| `title` | varchar(255) | |
| `slug` | varchar(255) | Unique with `org_id` |
| `current_content_md` | text | Default empty string |
| `version` | integer | Default 1; incremented on publish |
| `updated_at` | timestamptz | |
| `git_export_enabled` | boolean | Default false; no API |
| `git_export_path` | varchar(512) nullable | |
| `last_git_export_commit` | varchar(64) nullable | |

Constraint: `uq_docs_org_id_slug`.

There is **no** index on `(org_id, updated_at)` at head. Migration `dda4699585d1` dropped it and did not recreate it. Listing documents by organization sorts without that index.

### `run_logs`

| Column | Type | Notes |
|---|---|---|
| `id` | integer identity PK | |
| `source_id` | integer FK `sources.id` CASCADE | |
| `started_at` | timestamptz | |
| `finished_at` | timestamptz nullable | |
| `outcome` | varchar(30) | `running`, success variants, `skipped`, `failed` |
| `error_message` | text nullable | |

There is no index on `(source_id, started_at)`, so run history reads scan.

### `doc_updates`

| Column | Type | Notes |
|---|---|---|
| `id` | integer identity PK | |
| `source_id` | integer FK `sources.id` CASCADE | |
| `diff_id` | integer FK `diffs.id` SET NULL | |
| `doc_id` | integer FK `docs.id` CASCADE | |
| `section_key` | varchar(255) | Heading text |
| `previous_content` | text nullable | |
| `new_content` | text | |
| `llm_model_used` | varchar(100) nullable | |
| `token_usage` | integer nullable | |
| `status` | varchar(20) | `initial`, `published`, `rejected` |
| `created_at` | timestamptz | |

This is the audit trail. It is append-only in normal operation; there is no update or delete API.

### `org_llm_usage`

| Column | Type | Notes |
|---|---|---|
| `id` | integer identity PK | |
| `org_id` | integer FK `organizations.id` CASCADE | |
| `period_start` | timestamptz | |
| `period_end` | timestamptz | |
| `tokens_used` | bigint | Default 0 |
| `call_count` | integer | Default 0 |
| `token_quota` | bigint | Default 0, which means unlimited |

There is no unique constraint on `(org_id, period_start)`; the application selects the current period. Concurrent first writes could create duplicate period rows.

## 3. Relationships

```mermaid
erDiagram
    organizations ||--o{ org_memberships : has
    users ||--o{ org_memberships : joins
    users ||--o{ refresh_tokens : owns
    organizations ||--o{ sources : owns
    organizations ||--o{ docs : owns
    organizations ||--o{ org_llm_usage : meters
    sources ||--o{ snapshots : produces
    sources ||--o{ diffs : produces
    sources ||--o{ run_logs : records
    sources ||--o{ doc_updates : records
    docs ||--o{ doc_updates : audited_by
    diffs |o--o{ doc_updates : results_in
    snapshots |o--o{ diffs : from
    snapshots ||--o{ diffs : to
```

`docs.source_id` is a logical reference only at the database level. Deleting a source therefore relies on application behavior to remove its docs; the database will not cascade them through that column. The source deletion handler does remove associated docs explicitly. Verify this before any manual source deletion.

## 4. Deletion behavior

| Delete | Effect |
|---|---|
| Organization | Cascades memberships, sources, docs, usage rows; sources cascade snapshots, diffs, run logs, doc updates |
| User | Cascades memberships and refresh tokens; the user's own `invited_to_org_id` reference disappears with the row |
| Source | Cascades snapshots, diffs, run logs, doc updates; documents are removed by application code, not by the `docs.source_id` column |
| Document | Cascades its `doc_updates`; `diffs` remain because they belong to the source |
| Diff | `doc_updates.diff_id` becomes null |
| Snapshot used as `from_snapshot_id` | `diffs.from_snapshot_id` becomes null |
| Snapshot used as `to_snapshot_id` | The diff is deleted |

Snapshots and diffs are also removed by the retention job after 90 days, if the job is ever scheduled.

## 5. Schema drift and migration notes

At Alembic head:

- `docs.source_id` has no foreign key, although the model and design imply one.
- `docs (org_id, updated_at)` is not indexed.
- `snapshots (source_id, fetched_at)` is ascending, not descending.
- `sources.doc_target_id` no longer exists; documents are found by `source_id`.
- `fe69f7664515` is an empty no-op migration.
- The migration chain is linear: `0001 -> 0002 -> 0003 -> 0004 -> dda4699585d1 -> 0005 -> fe69f7664515 -> 0006 -> 0007`.

When autogenerating a migration, expect Alembic to propose recreating the dropped FK/index. Review the proposal rather than applying it blindly; the model and database intentionally diverge here only as historical residue, not as a design choice.

## 6. Direct database operations

Some features have no API and require SQL:

```sql
-- Enable public docs for a verified custom domain.
UPDATE organizations
SET custom_domain = 'docs.customer.example',
    custom_domain_verified_at = now()
WHERE id = 42;

-- Set a finite monthly token quota (0 means unlimited).
UPDATE org_llm_usage
SET token_quota = 1000000
WHERE org_id = 42
ORDER BY period_start DESC
LIMIT 1;

-- Enable git export for a document.
UPDATE docs SET git_export_enabled = true WHERE id = 7;
```

Take a backup first, and keep these operations in a reviewed runbook. They bypass API validation and audit logging.
