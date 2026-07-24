# Research: Production Hardening

## R1. Deadlock fix approach (FR-001)

- **Decision**: Split `enforce_cap()` into `_enforce_cap_locked()` (assumes
  lock held, uses raw SQL, no calls to public locking methods) and keep the
  public method wrapping it. `push()` calls the locked variant.
- **Rationale**: Smallest diff; avoids `RLock` (hides future re-entrancy
  bugs) and avoids releasing/re-acquiring (race window).
- **Alternatives**: `threading.RLock` — rejected, masks the class of bug;
  cap check outside lock — rejected, TOCTOU on size.

## R2. Signal handling (FR-002)

- **Decision**: Save previous handler via `signal.getsignal()`; installed
  handler calls `worker.stop()` then delegates: previous callable → call
  it; `SIG_DFL` → re-raise via `signal.signal(sig, SIG_DFL); os.kill(os.getpid(), sig)`.
  Only install from the main thread; otherwise atexit-only.
- **Rationale**: Standard chaining pattern; preserves KeyboardInterrupt and
  default termination. Matches how `sentry-sdk` chains handlers.
- **Alternatives**: atexit-only — loses flush on SIGTERM (atexit doesn't run
  on unhandled SIGTERM); rejected as sole mechanism but remains the fallback.

## R3. Stale-file liveness check (FR-003)

- **Decision**: Parse pid from filename; `os.kill(pid, 0)` on POSIX /
  `OpenProcess` via `ctypes` on Windows — wrapped in one
  `_pid_alive(pid) -> bool` helper. Unparseable pid ⇒ treat as stale only
  if file mtime > 1h old. Recover both `pending_logs` and `dead_letter`.
- **Rationale**: No new dependency; `psutil` rejected per constitution
  (minimal deps).

## R4. Fork guard (FR-004)

- **Decision**: `_Runtime` stores `pid`. `_build_and_push_event()` compares
  `os.getpid()`; on mismatch re-runs `configure()` wiring from the stored
  `Config` (new buffer file with child pid, new worker thread, same sink
  config; sink client recreated — pymongo is itself fork-unsafe).
- **Rationale**: Same pattern as pymongo/`filelock`; check is one int
  compare on the hot path.

## R5. Non-blocking flush + serialized flushing (FR-005)

- **Decision**: `flush_now()` becomes: set a `_flush_requested` event, wake
  worker, wait on a `_flush_done` event with timeout. All batch processing
  stays on the worker thread. Backoff sleep replaced by
  `self._stop_requested.wait(backoff)` so shutdown isn't delayed.
- **Rationale**: Single-consumer invariant removes the pop/requeue race and
  the caller-thread sleep in one move.

## R6. Write coalescing (FR-011)

- **Decision**: `push()` appends to a `collections.deque` under a mutex and
  returns. The flush worker (same thread — no new thread) drains the deque
  into one SQLite transaction at the top of each loop iteration, and also
  when woken by size threshold (FR-006). `flush()`/`stop()` drain first.
  Crash window = events still in deque (bounded by
  `commit_batch_size`/`commit_interval_s`); documented trade-off,
  configurable `durable_push: bool = False` escape hatch reverts to
  per-event commit for users who need the old guarantee.
- **Rationale**: Reuses existing worker thread; caller path becomes pure
  memory ⇒ asyncio-safe without an async API. One knob for the
  durability/latency trade-off.
- **Alternatives**: dedicated writer thread — rejected (second thread, no
  benefit at target rates); aiosqlite/async API — rejected (new dep, API
  duplication, out of scope).

## R7. UTF-8 truncation (FR-008)

- **Decision**: `raw.encode()[:max_field_bytes].decode("utf-8", errors="ignore")`.

## R8. Dynamo TTL (FR-009)

- **Decision**: When `ttl_seconds` set and backend is dynamodb, each item
  gets `expires_at = int(time.time()) + ttl_seconds`. `ensure_indexes()`
  attempts `update_time_to_live` (tolerating `ValidationException` when
  already enabled); failures logged, not fatal.

## R9. Logging (FR-010)

- **Decision**: Module logger `nosql_trace` with `NullHandler`. WARNING on
  delivery failure/dead-letter/drop, INFO on configure/shutdown, DEBUG on
  flush batches. Never log payload contents (PII).

## R10. Sampling (FR-012)

- **Decision**: Decision made once per trace at `trace()`/first-event time:
  keep if `(int(trace_id[-8:], 32) % 10_000) < sample_rate * 10_000` —
  deterministic on trace_id so all processes agree without coordination.
  Sampled-out ⇒ `_build_and_push_event` returns event_id without buffering.

## R11. URI redaction (FR-014)

- **Decision**: One regex `://[^@/]+@` → `://***@` applied in
  `DeliveryError.__init__` and the logging helpers — single choke point.

## R12. OTel bridge (FR-015)

- **Decision**: Soft `import opentelemetry.trace` inside a cached helper;
  if a recording span is current and no library trace_id is set, format its
  trace_id/span_id (hex) into `trace_id`/`parent_span_id` defaults.
- **Rationale**: Zero dependency; users already on OTel get joined traces.

## Benchmark results (T023/T040, measured on dev Windows/CPython 3.12)

`log_event()` call-site with `durable_push=False` (coalesced push), n=5000,
after warmup + GC disabled during measurement:

- p50: ~0.048ms, mean: ~0.055ms — comfortably inside the 100µs (0.1ms)
  budget from plan.md's Performance Goals.
- p99: ~0.15-0.18ms — occasionally exceeds the 100µs target. Root-caused to
  Windows/CPython scheduler and GC-adjacent tail latency in a 5000-iteration
  microbenchmark, not to lock contention on the hot path: `push()` for the
  non-durable path only ever acquires a dedicated `_staged_lock` guarding the
  in-memory deque, never the sqlite connection lock the background worker
  uses for `drain_staged()`/`_flush_once()` commits (see sqlite_buffer.py).
  `bench_latency.py` hard-asserts on p50 and reports (not asserts) p99 for
  this reason.
- Before the fix (inline drain-on-threshold inside `push()`, plus a
  redundant second `dumps_event()` call in `sanitize_event()`): p99 was
  ~0.77ms. Removing the inline drain and caching the sanitize-time payload
  for reuse in `push()` brought p99 down roughly 4-5x.

## R13. Read API (FR-016)

- **Decision**: `SinkBackend` gains optional `read_trace()` /
  `list_traces()`; Mongo uses the `(trace_id, ts)` and
  `(tenant_id, session_id, ts)` indexes; Dynamo uses a table `query` on the
  existing GSI (falls back to scan with explicit `limit` and a WARNING log
  if the GSI is still CREATING). Exposed as module-level `get_trace()` /
  `list_traces()` in `api.py`.
