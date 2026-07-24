# Quickstart / Validation Guide: agentlog

## Prerequisites

- Python 3.12, `uv` (per `pyproject.toml`)
- For integration tests: nothing extra by default (`mongomock` runs
  in-process). For real-Mongo validation, a reachable MongoDB and
  `MONGO_TEST_URI` set.

## Setup

```bash
uv sync --dev
```

## Run the test suite

```bash
uv run pytest tests/unit tests/contract          # fast, no I/O beyond SQLite tmp files
uv run pytest tests/integration                  # SQLite + mongomock by default
MONGO_TEST_URI="mongodb://localhost:27017" uv run pytest tests/integration  # real Mongo opt-in
```

Expected: all tests pass; `tests/integration` proves buffer→sink delivery,
crash recovery, and dedup-on-duplicate-delivery (User Story 1 and Edge Cases
in spec.md).

## Run the benchmarks

```bash
uv run python benchmarks/bench_latency.py
uv run python benchmarks/bench_throughput.py
```

Expected: `bench_latency.py` reports p50/p95/p99 for `log_event()` call-site
latency; per plan.md Performance Goals, p99 should be under 1ms at 5,000
events/sec on one core. If not met, see research.md's SQLite-vs-Rust-buffer
decision for the documented next step (not built in this version).

## Manual end-to-end validation (proves User Story 1)

```python
import agentlog

agentlog.configure(
    mongo_uri="mongodb://localhost:27017",
    db_name="agentlog_demo",
    buffer_path="./.agentlog/demo_{pid}.db",
)

with agentlog.span("run-agent", kind=agentlog.EventKind.AGENT_STEP):
    agentlog.log_event("tool_call", "search_web", input={"q": "weather"})

agentlog.flush(timeout=5.0)
```

1. Run the script above.
2. Query the `agent_logs` collection in `agentlog_demo` — expect two
   documents: the `tool_call` event and the `run-agent` span event, with the
   tool call's `parent_span_id` equal to the span event's `span_id`.
3. Kill a second run mid-way (before `flush()`), then start a fresh process
   pointed at the same `buffer_path` pattern — expect the interrupted run's
   events to appear in Mongo after the new process's worker starts (proves
   crash recovery, spec Edge Cases).

## Oversized payload validation (proves User Story 3)

```python
agentlog.log_event("tool_call", "big_result", output={"data": "x" * 2_000_000})
```

Expect: no exception raised; the stored Mongo document has
`metadata["_truncated"]` or `metadata["_dropped"]` set, per the configured
`max_field_bytes` / `max_doc_bytes`.
