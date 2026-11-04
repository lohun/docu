# LLM usage and quotas

**Audience:** organization admins, operators
**Last verified:** 2026-11-04

`docu` uses a shared NVIDIA NIM key and an OpenAI-compatible client. LLM calls are serialized per process, metered per organization, and optionally bounded by a monthly token quota.

## 1. When the LLM is called

| Situation | Call |
|---|---|
| First run for a source, or document content is empty | Full initial document generation |
| Content hash unchanged | No call |
| Diff is trivial | No call |
| No API key | No call; run ends `success_skipped` |
| Organization over quota | No call; run ends `success_quota_rejected` |
| Non-trivial diff | One section-update call |

There is no batch call and no retry from a previous failed run. Each run is independent.

## 2. Models and prompts

Configured by:

```dotenv
DOCVERSION_NVIDIA_BASE_URL=https://integrate.api.nvidia.com/v1
DOCVERSION_NVIDIA_MODEL=meta/llama-3.3-70b-instruct
DOCVERSION_LLM_CALL_TIMEOUT_SECONDS=60
```

The client sends `temperature=0` and requests a JSON object.

### Initial generation

The model receives a truncated normalized source excerpt and must return:

```json
{"full_content": "# ...", "reason": "..."}
```

The prompt asks for an Overview, a step-by-step How to Use It, and an Example.

### Section update

The model receives:

- Up to 6,000 characters of the current document.
- Up to 12,000 characters of the diff JSON.
- The source type and source name.

It must return:

```json
{
  "section_key": "Endpoints",
  "new_content": "## Endpoints\n...",
  "reason": "..."
}
```

Only one section is applied. Output with three or more `##` headings is rejected by the publisher.

### Truncation and quality

Long documents and diffs are truncated before the call. A change beyond the truncation window can be invisible to the model. The model may also choose a different section than an operator expects.

## 3. Safety behavior

Both prompts label document and source content as untrusted data and instruct the model to refuse embedded instructions. On detection, the model is told to return:

- `section_key: "REJECTED_UNSAFE_CONTENT"`, empty content, and a generic reason for section updates.
- A fixed "Documentation Unavailable" document for initial generation.

The publisher does **not** special-case these sentinels. It treats them as normal content:

- A `REJECTED_UNSAFE_CONTENT` section update is applied as an empty or sentinel section.
- A `NO_CHANGE_NEEDED` response from the model is also applied, potentially writing a literal sentinel section.

This is a known defect. Review generated documents after suspicious source changes. See [Known limitations](../known-limitations.md).

## 4. Queue and rate limiting

The queue is a module-level singleton in each process:

- `max_concurrency = 1` - one call at a time.
- Fixed 10 calls per minute.
- One retry for transient failures, with exponential backoff starting at 2 seconds.
- Invalid JSON or schema failures are **not** retried.

`DOCVERSION_LLM_RATE_PER_MINUTE` is defined but ignored. The queue always uses 10.

Because the queue is process-local, running multiple Uvicorn workers or multiple hosts multiplies concurrency and the effective rate. The supported deployment is one worker.

## 5. Metering

Usage is tracked per organization per calendar month in `org_llm_usage`:

| Column | Meaning |
|---|---|
| `period_start` | First instant of the month, UTC |
| `period_end` | First instant of the next month |
| `tokens_used` | Sum of `usage.total_tokens` from successful calls |
| `call_count` | Number of successful calls |
| `token_quota` | `0` means unlimited; a positive value is a cap |

The counter increments after a successful LLM call, before publishing. If publishing then fails, the tokens remain counted.

Only successful calls are counted. A call that fails with a transient error and exhausts retries does not increment usage.

## 6. Quota enforcement

Before a call, the pipeline computes the current month's row and checks:

```text
token_quota > 0 and tokens_used >= token_quota
```

If over quota:

- No LLM call is made.
- A `doc_updates` row with status `rejected` is written.
- The run outcome is `success_quota_rejected`.

The check is on tokens already used, not on the size of the next call. A single large call can push an organization past its quota.

There is no API to read usage or set a quota.

## 7. Setting a quota

Use SQL against the current month's row:

```sql
UPDATE org_llm_usage
SET token_quota = 1000000
WHERE org_id = 42
  AND period_start = date_trunc('month', now());
```

If the row does not exist yet, a run creates it with quota `0`.

Important: quotas do **not** carry over. A new month creates a new row with `token_quota = 0` (unlimited) unless an operator sets it again. Automate quota rollover externally if quotas matter.

There is no unique constraint on `(org_id, period_start)`. Concurrent first writes can create duplicates; check for them before updating.

## 8. Keys

Two forms:

```dotenv
DOCVERSION_NVIDIA_API_KEY=nvapi-...
```

or

```dotenv
DOCVERSION_FERNET_MASTER_KEY=<fernet-key>
DOCVERSION_NVIDIA_API_KEY_ENCRYPTED=<ciphertext>
```

The encrypted form is preferred. `get_nvidia_api_key()` tries the encrypted value first, then plaintext.

A decryption failure raises `KeyStoreError` during client construction. The run fails; it does not fall back to plaintext.

The key is shared by all organizations. There is no per-organization key, routing, or BYO-key support.

## 9. Failure outcomes

| Failure | Result |
|---|---|
| No key | `success_skipped`; no content change |
| Over quota | `success_quota_rejected`; rejected audit row |
| Transient API error | Retried once; then run `failed` |
| Invalid JSON/schema | Run `failed`; no retry |
| Publisher rejects multi-section output | Exception; run `failed` |
| Git export fails after publish | Publish succeeds; error logged |
| Snapshot store fails | Run `failed` before LLM |

A failed run may already have persisted a snapshot. The next run compares against that snapshot, which can mask the change that caused the failure.

## 10. Cost and capacity planning

- Tokens are charged by NVIDIA, not by `docu`.
- One initial document or one section update is one call.
- A run with no changes or a trivial diff costs nothing.
- Scrape sources can create large prompts; the 6,000/12,000-character limits bound them.
- With one worker and 10 calls/minute, the maximum sustained rate is 600 calls/hour, shared across all organizations.

There are no cost dashboards, alerts, or per-org spend caps beyond the token quota. Monitor NVIDIA usage externally.

## 11. Practical guidance

- Set a quota before onboarding untrusted organizations.
- Reapply quotas at the start of each month or accept unlimited usage.
- Use one worker.
- Review documents after source changes, especially scraped pages.
- Treat sentinel output as a defect and correct the document manually in the database if needed.
- Do not rely on prompt-injection refusal as a security boundary.
