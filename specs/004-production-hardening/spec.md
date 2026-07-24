# Feature Specification: Production Hardening

**Branch**: `004-production-hardening` | **Date**: 2026-07-24
**Source**: Five-axis code review of the library (2026-07-24). Addresses all
Critical, Required, and Missing findings.

## User Scenarios

1. **High-volume agent service** (gunicorn, multiple workers, fork model)
   logs events continuously; no deadlocks, no cross-process buffer theft,
   no corruption after fork, and process shutdown (SIGTERM/Ctrl+C) still
   terminates the app while flushing best-effort.
2. **Async agent framework** (asyncio) calls the logging API from the event
   loop without blocking on disk I/O.
3. **Operator** inspects pipeline health with accurate numbers, controls
   volume via sampling, redacts PII before persistence, and reads traces
   back out of the store.

## Functional Requirements

### Critical fixes (correctness)

- **FR-001**: `SQLiteBuffer.push()` MUST NOT deadlock; cap enforcement runs
  without re-acquiring the non-reentrant lock. Regression test at event 100+.
- **FR-002**: The library MUST NOT replace process signal disposition.
  SIGTERM/SIGINT handling chains any pre-existing handler and preserves
  default termination semantics; `atexit` remains the primary flush hook.
- **FR-003**: Stale-buffer recovery MUST only claim files whose owning pid
  is not alive; live sibling processes' buffers are never opened or deleted.
  `dead_letter` rows are recovered along with `pending_logs`.
- **FR-004**: After `os.fork()`, the child MUST detect the pid change on
  first push and transparently re-initialize its own buffer file and worker
  (pymongo-style fork guard). Parent state is never shared.
- **FR-005**: `flush()`/`flush_now()` MUST NOT sleep or run retry backoff in
  the caller's thread. Flushing is signaled to the worker; the caller waits
  (bounded by timeout) on completion. Flush execution is serialized so the
  worker loop and explicit flush never process the same batch concurrently.

### Required fixes

- **FR-006**: `push()` wakes the worker when pending count reaches
  `batch_size` (wire the existing `notify_size_threshold()`).
- **FR-007**: `trace_health()` reports `buffer_size_bytes` as actual file
  bytes, and a real `retries` counter distinct from `failed`.
- **FR-008**: Field truncation operates on UTF-8 **bytes**, never slicing
  mid-codepoint, and never exceeds `max_field_bytes`.
- **FR-009**: `ttl_seconds` on the DynamoDB backend writes an epoch-seconds
  `expires_at` attribute (documented as the table's TTL attribute).
  Configuring it is no longer silently ignored.
- **FR-010**: The library emits diagnostics through
  `logging.getLogger("nosql_trace")` at failure and lifecycle points;
  `fail_silently=True` governs raising, not logging.
- **FR-011**: `push()` amortizes SQLite commits: events coalesce in a small
  in-memory queue drained to SQLite in batched transactions by a writer
  thread, making the caller path memory-only (this also satisfies the
  asyncio non-blocking scenario). Durability window bounded by
  `commit_interval_s` (default 0.2s) / `commit_batch_size` (default 200).

### Missing capabilities

- **FR-012**: Ratio sampling: `sample_rate: float = 1.0` config; sampling
  decision is per-trace (all events of a kept trace are kept) so traces are
  never partially recorded.
- **FR-013**: Redaction hook: `redact_callback: (LogEvent) -> LogEvent`
  config field applied before sanitize/buffer, for PII scrubbing.
- **FR-014**: Connection-string credentials MUST never appear in stored
  error reasons, logs, or `export_dead_letters()` output (URI userinfo
  redacted from all error strings).
- **FR-015**: OpenTelemetry interop: when `opentelemetry-api` is installed
  and a span context is active, `trace_id`/`parent_span_id` default from it
  (soft import; zero hard dependency).
- **FR-016**: Minimal read API: `get_trace(trace_id) -> list[dict]` and
  `list_traces(tenant_id=None, session_id=None, limit=100) -> list[dict]`,
  backed by the existing indexes on each backend.
- **FR-017**: Package ships a `py.typed` marker.
- **FR-018**: Metrics semantics fixed: `queued` incremented on push,
  `dropped` reserved for dropped events, new `index_failures` and `retries`
  counters.

## Out of Scope

- Full async (`await`-native) API surface — FR-011 makes the sync API
  non-blocking, which covers the asyncio scenario without duplicating the API.
- Query dashboard/UI; anything beyond the two read helpers.
- Exporting metrics to Prometheus/OTel metrics.

## Success Criteria

- All existing tests pass; new regression tests for FR-001..FR-005 pass.
- 10k-event soak on 4-worker forked server: zero deadlocks, zero lost
  events (dead-lettered ones counted), process exits on SIGTERM ≤ shutdown
  timeout.
- `log_event()` p99 < 100µs (memory-only path, FR-011).
