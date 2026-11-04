# Concepts

**Audience:** API consumers, organization admins
**Last verified:** 2026-11-04

## The domain in one diagram

```text
Organization
  ├── Memberships (user + role)
  ├── Sources
  │     ├── Snapshots (fetched versions)
  │     ├── Runs (pipeline attempts)
  │     ├── Diffs (changes between snapshots)
  │     └── Docs (usually one per source)
  │           └── Doc updates (audit trail)
  └── LLM usage (monthly tokens and quota)
```

## Organization

The tenant boundary. Every source, document, membership, and usage row belongs to exactly one organization. Cross-organization object ids are not readable through the API even when the numeric id exists.

Registration creates one organization per user, named after the email local part. There is **no API to create additional organizations**, rename the organization, or delete it.

`slug` identifies the organization internally and is used in git export paths. `custom_domain` optionally routes public document reads.

## Membership and role

A membership joins a user to an organization with one role:

```text
owner > admin > member > viewer
```

The role gates actions, not object visibility: viewers can see all sources and documents in their organization, including run history and diffs.

## Source

A watched location. Two types are accepted:

- `openapi` - a JSON or YAML OpenAPI document.
- `scrape` - one or more public web pages.

A source stores:

- Name, target URL, fetch interval (minimum 300 seconds), active flag.
- Optional CSS scope selector for scraped pages.
- No schedule of its own that the current runtime acts on. The interval is stored, but no scheduler executes it.

Source URLs are validated against private, loopback, link-local, reserved, and multicast address ranges. The check happens when the source is created or updated and again when the adapter fetches.

## Snapshots

Each fetch produces a snapshot:

- `content_hash` - SHA-256 of the normalized content.
- `raw_storage_ref` - where the raw bytes live (local path or Cloudinary public id).
- `screenshot_storage_ref` - optional screenshot, usually first page of a scrape.
- `normalized_excerpt` - a short preview for operators.

OpenAPI sources are canonicalized to compact JSON before hashing, so formatting-only differences do not create a snapshot-level change. Scrape sources are normalized (ads, scripts, tracking attributes, and timestamps removed) before hashing.

A snapshot is written even if the later LLM or publish step fails. This affects the baseline used by the next run.

## Diff

A comparison between the latest snapshot and the new one. `diff_type` is `openapi` or `scrape`.

- OpenAPI diffs contain a `changes` array with added, removed, and changed paths.
- Scrape diffs contain a unified diff and a change ratio.
- `is_trivial` is true for whitespace-only text changes or changes below a 2% ratio. Trivial diffs do not call the LLM.
- OpenAPI changes are never trivial.

## Document

The generated markdown for a source. A document has:

- `org_id`, `source_id`, `title`, `slug`.
- `current_content_md` and a monotonically increasing `version`.
- `git_export_enabled` and export bookkeeping.

Documents are created lazily by the first pipeline run for a source, not by source creation. The initial run may create an empty document if no LLM key is available.

There is no API to edit a document manually, rename it, delete it, or restore an old version. Deleting the source deletes its document and audit rows.

## Doc update

An append-only audit row for a document change:

- `initial` - the first generated document.
- `published` - a section replacement that was applied.
- `rejected` - a quota decision that prevented the LLM call. Invalid LLM output fails the run instead of writing a `rejected` row.

Each row carries `section_key`, `previous_content`, `new_content`, `llm_model_used`, `token_usage`, and a timestamp. This is what the history endpoint returns.

## Run

One pipeline attempt, recorded in `run_logs` with `running`, a success outcome, `skipped`, or `failed`. Run history is the authoritative place to see why a `run-now` request did not produce a change, because the HTTP response is always `202`.

## Public document

A document readable without authentication when the request's `Host` header matches an organization's `custom_domain` and the domain is marked verified. The slug is unique only within the organization, so the same slug can exist on different domains.

There is no public route based on organization id or API hostname.

## LLM usage

A per-organization, per-calendar-month row with `tokens_used`, `call_count`, and `token_quota`. A quota of `0` means unlimited. The quota is checked before initial generation and before a section update.

There is no API to read or set usage. Quotas are database-managed, and a new month starts with a new row whose quota is `0` (unlimited) unless someone sets it.

## What is intentionally absent

- A frontend.
- A scheduler process.
- Human approval before publishing.
- Manual document editing.
- API tokens.
- Pagination.
- Organization creation beyond registration.
- Webhooks and notifications.
