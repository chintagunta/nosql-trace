# Data Model: Production Hardening

No changes to `LogEvent` / `LLMUsage` field sets. Changes are to config,
runtime state, storage attributes, and counters.

## Config (modified)

| Field | Type | Default | Notes |
|---|---|---|---|
| `sample_rate` | float | 1.0 | 0.0–1.0; validated in `__post_init__` (FR-012) |
| `redact_callback` | `(LogEvent) -> LogEvent \| None` | None | run before sanitize; returning None drops event (FR-013) |
| `commit_batch_size` | int | 200 | deque→SQLite txn size (FR-011) |
| `commit_interval_s` | float | 0.2 | max deque residence time (FR-011) |
| `durable_push` | bool | False | True ⇒ legacy per-event commit (FR-011) |

## _Runtime (modified)

| Field | Type | Notes |
|---|---|---|
| `pid` | int | set at `configure()`; mismatch ⇒ fork re-init (FR-004) |

## SQLiteBuffer (behavioral)

- New in-memory `deque[LogEvent]` staging area (FR-011); `size()` includes it.
- `_enforce_cap_locked()` private variant (FR-001).
- `_pid_alive(pid)` gate in `_recover_stale_files`; recovers `dead_letter`
  rows too (FR-003).

## Dynamo item (modified)

| Attribute | Type | Notes |
|---|---|---|
| `expires_at` | N (epoch s) | present iff `ttl_seconds` configured (FR-009) |

## Metrics (modified)

| Counter | Semantics |
|---|---|
| `queued` | incremented on every accepted push (FR-018) |
| `flushed` | delivered to sink (unchanged) |
| `failed` | events in failed delivery attempts (unchanged) |
| `retries` | requeue operations (new, FR-007/FR-018) |
| `dropped` | events dropped (cap, sampling excluded) (FR-018) |
| `index_failures` | index/GSI/TTL setup failures (new, FR-018) |

## trace_health() snapshot (modified)

| Key | Change |
|---|---|
| `buffer_size_bytes` | actual buffer file size in bytes (FR-007) |
| `pending` | row count + staged deque length |
| `retries` | real counter, no longer aliased to `failed` |

## FlushWorker (behavioral)

- `_flush_requested` / `_flush_done` events (FR-005); single-consumer:
  only the worker thread executes `_flush_once`.
- Backoff uses `stop_requested.wait(backoff)` not `time.sleep`.

## State transitions (unchanged)

`staged (deque) → pending_logs → [delivered | dead_letter] → (replay) → pending_logs`
— staging is the only new state; crash in staged state loses ≤
`commit_batch_size` events unless `durable_push=True`.
