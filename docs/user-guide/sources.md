# Sources and runs

**Audience:** API consumers
**Last verified:** 2026-11-04

A source is a watched OpenAPI document or web location. Creating a source does not fetch it, create a document, or start a schedule. You must trigger the first run manually.

## 1. Create a source

`POST /orgs/{org_id}/sources` requires `member` or higher.

```json
{
  "name": "Pet Store API",
  "type": "openapi",
  "target_url": "https://petstore3.swagger.io/api/v3/openapi.json",
  "fetch_interval_seconds": 300,
  "css_scope_selector": null
}
```

Fields:

| Field | Required | Rules |
|---|---|---|
| `name` | yes | 1-255 characters |
| `type` | yes | `openapi` or `scrape` |
| `target_url` | yes | `http://` or `https://`, max 2048; must pass SSRF validation |
| `fetch_interval_seconds` | no | Default 300, minimum 300. Stored but not scheduled |
| `css_scope_selector` | no | Max 255; meaningful only for `scrape` |

Success returns `201` with the created source, including `id`, `org_id`, `is_active: true`, and `created_at`.

Common failures:

- `400 invalid or restricted target URL: ...` - private, loopback, link-local, reserved, multicast, or unresolvable target.
- `422` - invalid body, unsupported type, or interval below 300.

The URL is validated again at fetch time. The validator rejects credentials in the URL and only accepts HTTP/HTTPS.

## 2. OpenAPI sources

The adapter:

- Fetches with a 30-second timeout and follows redirects.
- Accepts JSON or YAML.
- Canonicalizes to compact, key-sorted JSON.
- Uses the canonical JSON for hashing and diffing.

Consequences:

- Reformatting, key order changes, and whitespace do not create a diff.
- Comments in YAML are lost.
- A redirect to a private address is not revalidated; see [Known limitations](../known-limitations.md).

Use the URL of the raw specification, not an HTML documentation page.

## 3. Scrape sources

The adapter:

- Uses Playwright Chromium by default, or Selenium Chrome when `DOCVERSION_HEADLESS_BROWSER=selenium`, falling back to `httpx` when the browser is unavailable.
- Crawls same-host links breadth-first, up to 25 pages.
- Revalidates each discovered page URL against the SSRF rules.
- Applies `css_scope_selector` when provided.
- Removes scripts, styles, iframes, SVG, canvas, templates, ad/analytics/cookie/banner/promo/tracking/sponsored elements.
- Removes volatile attributes such as `data-*`, `ng-*`, `aria-atomic`, and `aria-live`.
- Normalizes ISO timestamps.
- Captures a full-page screenshot of the first page when Playwright or Selenium is active.

Without Chromium or Chrome, JavaScript-rendered content is missing and may produce false "no change" results.

## 4. List and get sources

```http
GET /orgs/{org_id}/sources
GET /orgs/{org_id}/sources/{source_id}
```

Viewer and above. Listing is ordered by id descending and is not paginated.

## 5. Update a source

`PATCH /orgs/{org_id}/sources/{source_id}` requires `member` or higher. All fields are optional:

```json
{
  "name": "Pet Store API v2",
  "target_url": "https://example.com/openapi-v2.json",
  "fetch_interval_seconds": 600,
  "css_scope_selector": "#main",
  "is_active": false
}
```

You cannot change `type` after creation. Changing `target_url` runs the SSRF validator. Setting `is_active: false` blocks `run-now` with `400 cannot trigger inactive source`.

Updating a source does not reset its snapshots. The next run compares the new target against the last snapshot from the old target, which can produce a large diff.

## 6. Delete a source

`DELETE /orgs/{org_id}/sources/{source_id}` requires `admin` or higher.

Deletion:

- Best-effort deletes raw snapshot blobs and screenshots.
- Deletes `doc_updates`, `diffs`, `snapshots`, `run_logs`, and associated `docs`
  for the source.
- Deletes the source row.
- Returns `{"status": "deleted"}`.

Deletion is immediate and has no undo. Take a database and blob backup first if the audit trail matters.

## 7. Trigger a run

`POST /orgs/{org_id}/sources/{source_id}/run-now` requires `member` or higher and is rate-limited to 10 per minute per organization.

```http
POST /orgs/7/sources/3/run-now
X-CSRF-Token: <csrf>
```

Response:

```json
{"status": "enqueued", "source_id": "3"}
```

Reality:

- The pipeline runs **inside the request**, before the response is sent.
- A slow fetch or LLM call holds the request and the Nginx proxy connection.
- A failed run still returns `202`.
- A concurrent run in the same process returns `202` and writes a `skipped` run log.
- With multiple processes, the lock does not prevent overlap.

The response has no run id. Find the new run through the history endpoint.

## 8. Run history and outcomes

```http
GET /orgs/{org_id}/sources/{source_id}/runs
```

Viewer and above. Response is a list ordered by `started_at` descending:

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

| Outcome | Meaning |
|---|---|
| `running` | Started and not yet finished; can remain after a crash |
| `success_initial_doc` | First document generated and published |
| `success` | A section was updated and published |
| `success_no_change` | Content hash matched the latest snapshot |
| `success_trivial` | A diff existed but was whitespace-only or below 2% |
| `success_skipped` | No LLM key; nothing generated or published |
| `success_quota_rejected` | Org over quota; a `rejected` doc update was recorded |
| `skipped` | Another run was already in progress in this process |
| `failed` | An exception occurred; `error_message` has the text |

Run history is unbounded and not paginated. It is the only place pipeline errors are reported.

## 9. Run behavior in detail

```text
fetch source
  -> validate SSRF again
  -> normalize
  -> hash
  -> persist snapshot (raw blob + row)
  -> if no previous snapshot, or document empty: generate initial doc
  -> if hash unchanged: success_no_change
  -> compute diff
  -> if trivial: success_trivial
  -> if no LLM key: success_skipped
  -> if over quota: success_quota_rejected
  -> generate one section update
  -> publish to database
  -> optional git export / Cloudinary mirror
```

Important effects:

- **A snapshot is persisted before diffing and LLM generation.** A failed run leaves a snapshot behind, so the next run compares against the failed fetch, not the last successful publish.
- **The document is created lazily.** If the first run is skipped for lack of a key, an empty document exists; the next run sees it as empty and tries initial generation again.
- **No automatic retry.** Trigger another run manually.
- **No cancellation.** A long run continues until it finishes or the process dies.

## 10. Scheduling

`fetch_interval_seconds` is stored for future use. No process reads it to schedule runs. There is no cron entrypoint, no APScheduler start, and no worker command.

Options today:

- Call `run-now` from an external cron or systemd timer.
- Trigger runs manually.
- Do not expect retention to run either; it shares the missing scheduler.

If you add an external trigger, enforce your own overlap protection. The in-process lock only covers one process.

## 11. Practical guidance

- Use raw OpenAPI JSON/YAML URLs.
- Start with a narrow CSS selector for large sites.
- Keep sources small; a scrape can fetch 25 pages per run.
- Check run history after every manual trigger.
- Back up before deleting a source.
- Do not change a source URL without expecting a large diff.
- Do not rely on `fetch_interval_seconds` for scheduling.
