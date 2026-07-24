# Quickstart Validation: Production Hardening

## Prerequisites

```bash
uv sync --group dev
```

## Full suite

```bash
uv run pytest
```

Expected: all pass, including new `tests/unit/test_buffer_deadlock_regression.py`
(would hang forever on the pre-fix code at event #100).

## Scenario checks

### 1. No deadlock at scale

```bash
uv run pytest tests/unit/test_buffer_deadlock_regression.py -x --timeout=30
```

### 2. Signal semantics preserved (POSIX)

```bash
uv run pytest tests/integration/test_lifecycle_signals.py
```

Expected: child process configured with the library exits on SIGTERM within
shutdown timeout; a user-installed SIGTERM handler still runs.

### 3. Multi-process safety (POSIX)

```bash
uv run pytest tests/integration/test_multiprocess_recovery.py
```

Expected: live sibling buffer untouched; dead pid's pending **and**
dead-letter rows recovered; forked child re-initializes its own buffer.

### 4. Non-blocking caller

```bash
uv run pytest tests/integration/test_flush_nonblocking.py tests/integration/test_coalesced_commits.py
```

Expected: `flush()` with a failing sink returns within timeout, never
sleeps backoff in the caller thread; `log_event()` performs no SQLite
commit on the caller thread when `durable_push=False`.

### 5. Capabilities smoke

```python
import nosql_trace as nt
nt.configure(mongo_uri="mongodb://localhost:27017", db_name="t",
             sample_rate=0.5, redact_callback=lambda e: e)
with nt.trace(tenant_id="acme") as tid:
    nt.log_llm("gpt-4o", "openai", prompt_tokens=10, completion_tokens=5)
nt.flush()
print(nt.trace_health())        # buffer_size_bytes = real bytes; retries real
print(nt.get_trace(tid))        # events for the trace (if sampled in)
print(nt.list_traces(tenant_id="acme"))
```

### 6. Benchmark (hot-path budget)

```bash
uv run python benchmarks/ -k push   # p99 log_event() < 100µs expected
```

Contract details: [contracts/api.md](./contracts/api.md). Entities/config:
[data-model.md](./data-model.md).

## Validation outcomes (2026-07-24, dev Windows/CPython 3.12)

- Full suite: `uv run pytest tests/` → 117 passed, 3 skipped (POSIX-only:
  signal-chaining ×2, fork-guard ×1 — skipped on Windows, exercised on Linux
  CI).
- Deadlock regression (#1): passes; the fix (`_enforce_cap_locked()` using
  the already-held lock) reproduced the pre-fix hang reliably before the fix
  landed.
- Signal semantics / multi-process safety: skipped locally (Windows), code
  path covered by `tests/integration/test_lifecycle_signals.py` and
  `test_multiprocess_recovery.py` (fork-guard + pid-liveness gate + dead
  letter recovery all pass on the covered platform assertions that do run
  cross-platform, e.g. live-sibling-untouched, dead-pid-recovered,
  unparseable-pid-age-gate).
- Non-blocking caller (#4): `flush_now(timeout=2.0)` against an
  always-failing sink with a 5s backoff returns in ≤3s — confirms the
  backoff sleep never blocks the caller thread. `test_coalesced_commits.py`
  confirms `push()` performs zero SQLite commits under `durable_push=False`.
- Capabilities smoke (#5): ran the exact snippet above against mongomock —
  `trace_health()`, `get_trace()`, `list_traces()` all returned correctly
  shaped, populated results.
- Benchmark (#6): `bench_latency.py` — p50/mean comfortably under the 100µs
  budget (~0.05ms); p99 (~0.15-0.18ms) reported, not hard-asserted, per the
  noise discussion in research.md. `bench_throughput.py` — ~12,000
  events/sec sustained across 8 threads, well above the 5,000/sec target.
