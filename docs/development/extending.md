# Extending the system

**Audience:** contributors
**Last verified:** 2026-11-04

The codebase is small and factory-based. Extensions usually touch a protocol, a factory, a schema, and a test.

## Add a source type

A source adapter implements:

```python
class SourceAdapter(Protocol):
    async def fetch(self, source: Source) -> AdapterResult: ...
```

`AdapterResult` contains:

- `normalized: str` - stable text used for hashing and diff context.
- `raw_bytes: bytes` - bytes stored as the snapshot blob. Current adapters store canonical JSON or normalized text, not the original wire payload.
- `excerpt: str` - first 2048 characters stored on the snapshot record.
- `screenshot: bytes | None` - optional image.

Steps:

1. Add `app/adapters/<type>.py` implementing `SourceAdapter`.
2. Register it in `get_adapter()` in `app/adapters/base.py`.
3. Extend the request/response literals in `app/schemas/sources.py`:
   ```python
   type: Literal["openapi", "scrape", "yourtype"]
   ```
   The create and update schemas may each need the new member.
4. If the type needs a new diff algorithm, add one under `app/diff/` and register it in `get_diff_engine()`.
5. Add SSRF validation if the adapter accepts a URL. `create_source`/`update_source` validate only the URL field for supported types; a new URL-bearing adapter must call the same validator.
6. Add tests for fetch, normalization, hashing, and failure behavior.
7. Update the [sources guide](../user-guide/sources.md), [API reference](../api/sources.md), and [feature status](../reference/feature-status.md).

The existing `webapp` adapter demonstrates the pattern. It is implemented and registered in `get_adapter()`, but the API literal does not allow `"webapp"`, so it cannot be selected through HTTP.

### Adapter rules

- Return deterministic `normalized` output; unstable ordering creates false diffs.
- Keep `normalized` reasonably small; the full text is sent to the LLM.
- Do not follow arbitrary links. If you crawl, restrict to the same host and a hard page cap.
- Apply timeouts. The scrape adapter uses 30 seconds per page.
- Do not raise on empty content unless the pipeline should record a failure; return an empty result and let the diff handle it.
- Do not log credentials or full URLs with tokens.

## Add a diff engine

Implement `compute(store, from_snapshot, to_snapshot) -> DiffResult`:

```python
@dataclass(frozen=True)
class DiffResult:
    payload: dict
    is_trivial: bool
    diff_type: str
```

Register:

```python
def get_diff_engine(source_type: str):
    if source_type == "openapi":
        return OpenAPIDiffEngine()
    return TextDiffEngine()
```

Return JSON-serializable data; `diff_payload` is a PostgreSQL `JSONB` column. Mark `is_trivial=True` for whitespace-only or below-threshold changes. The pipeline publishes only non-trivial diffs.

Do not call an external diff service. The OpenAPI engine is a local recursive JSON walker despite its `oasdiff` label.

## Add a storage backend

`SnapshotStore` in `app/storage/__init__.py` requires:

```python
write_raw(snapshot_id: int, content: bytes, suffix: str = "raw") -> str
read_raw(raw_storage_ref: str) -> bytes
delete_raw(raw_storage_ref: str) -> None
list_refs() -> list[str]
```

`get_snapshot_store()` selects `local` or `cloudinary` from settings. Add a new backend by:

1. Implementing the protocol.
2. Adding the setting value and factory branch.
3. Updating `validate_settings()` for required credentials.
4. Adding tests that do not call the real provider.
5. Updating the configuration and deployment docs.

The pipeline calls `write_raw` for raw payloads and screenshots (with `suffix="png"`). Retention calls `delete_raw` for expired refs. `list_refs()` is used for orphan detection or maintenance.

## Add an API endpoint

1. Add a Pydantic schema under `app/schemas/`.
2. Add the handler to the relevant router, or create a new module.
3. Include the router in `create_app()` in `app/main.py`.
4. Require the current user and a tenant-scoped query. Follow the patterns in `app/routers/sources.py` and `app/routers/docs.py`.
5. Leave CSRF to the global middleware; do not disable it for unsafe methods.
6. Return `201` for creation and `204` for empty deletes where consistent.
7. Add tests for success, CSRF failure, unauthorized, insufficient role, and cross-tenant access.
8. Update `docs/api/` and `docs/reference/api-errors.md`.

### Authorization rules

- Use `require_org_member` for read endpoints and `require_org_role` for writes.
- The role hierarchy is `owner > admin > member > viewer`.
- Always filter by `org_id`, or join through an object that carries it.
- Do not add a route that requires `owner` unless you also add explicit tests; the dependency currently collapses admin and owner.

### Pagination

No endpoint paginates. If you add it, use a stable sort key and a cursor or `limit`/`offset` with a hard maximum. Update the response schema and the OpenAPI examples together.

## Change the pipeline

`app/scheduler/pipeline.py` orchestrates:

1. `get_adapter(source.type).fetch(source)`
2. Persist a `Snapshot` and blob.
3. Compare with the latest snapshot; skip if the hash is unchanged.
4. Compute and persist a `Diff`; skip trivial diffs.
5. Enforce org quota.
6. Generate a section update through the serialized `LLMQueue`.
7. Publish to the database, then best-effort git export.
8. Persist a `RunLog`.

When editing:

- Preserve the inline `trigger_pipeline_run` contract or update the API and docs; `run-now` calls it inline and returns `202` even on failure.
- Do not move DB publish behind git export; the database is authoritative.
- Keep quota increments in the same transaction as the LLM call accounting where possible.
- Treat failed runs carefully: snapshots are persisted before later steps, so a failed run can become the next diff baseline.
- Remember the source lock is process-local.

## Change section publishing

`app/publish/section_apply.py` extracts and replaces a Markdown section by heading. It refuses content with three or more top-level `##` headings to avoid whole-document replacement.

- Section matching is case-insensitive on the heading text.
- Missing sections are appended.
- Nested subsections are preserved.
- LLM sentinel keys `NO_CHANGE_NEEDED` and `REJECTED_UNSAFE_CONTENT` are **not** special-cased. Adding handling is a good first fix:
  ```python
  if section_update.section_key in {"NO_CHANGE_NEEDED", "REJECTED_UNSAFE_CONTENT"}:
      # record a rejected/no-op update instead of appending a section
  ```
- Full-document replacement raises `FullDocumentReplacementError`; decide whether that should be a failed run or a rejected update before changing it.

## Change the LLM layer

- `LLMClient` uses the OpenAI SDK against `DOCVERSION_NVIDIA_BASE_URL`.
- The key comes from encrypted storage first, then plaintext.
- Calls go through `LLMQueue`, which serializes, rate-limits, and retries transient errors once.
- Quota accounting uses `org_llm_usage` keyed by calendar month.
- `token_quota=0` means unlimited.
- `DOCVERSION_LLM_RATE_PER_MINUTE` is unused; the queue default is 10.
- `DOCVERSION_LLM_CALL_TIMEOUT_SECONDS` is used.

If you add a model or provider:

- Keep the JSON extraction and Pydantic validation.
- Preserve prompt-injection instructions.
- Add explicit handling for refusal and no-op outputs.
- Add timeout and retry behavior for the new provider.
- Update quota and metering tests.

## Add a background job

There is no scheduler entrypoint. `DocVersionScheduler` exists but is never started by `app.main`.

If you add a worker:

1. Create a separate process or systemd unit; do not run it inside each web worker.
2. Use a database advisory lock or a durable queue, not the in-process `asyncio.Lock`.
3. Make jobs idempotent.
4. Record outcomes in `run_logs` or a dedicated table.
5. Document deployment, failure recovery, and overlap behavior.
6. Test two concurrent workers to prove safety.

## Add a migration

See [Migrations](migrations.md). Model changes require a migration in the same commit. Update `tests/test_alembic_roundtrip.py` if the head’s predecessor changes.

## Update documentation

Every behavior change should update:

- The relevant user-guide page.
- The API reference, if the HTTP surface changes.
- `docs/reference/feature-status.md` if availability changes.
- `docs/known-limitations.md` if a defect is fixed or introduced.
- `docs/reference/environment-variables.md` for new settings.
- `.env.example` for new environment variables.

## Definition of done

- Tests pass.
- Migration round-trip passes, if models changed.
- New route has CSRF, auth, role, and tenancy tests.
- No secret is logged or returned.
- Docs and examples match the implementation.
- Known limitations are updated rather than silently ignored.
