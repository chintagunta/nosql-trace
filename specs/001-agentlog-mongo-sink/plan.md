# Implementation Plan: agentlog — Durable Log Sink for Agentic Workflows

**Branch**: `001-agentlog-mongo-sink` | **Date**: 2026-07-08 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/001-agentlog-mongo-sink/spec.md`

## Summary

`agentlog` is an embeddable Python library that lets an agent process record
structured events (`log_event()`, `span()`, `traced()`), durably buffer them
on local disk (SQLite/WAL), and deliver them to MongoDB in the background in
batches — with crash recovery, retry/backoff, size guardrails, and a
swappable buffer/sink interface. Built with minimal dependencies: the only
runtime dependency is the MongoDB driver (`pymongo`); everything else
(validation, serialization, ULIDs, buffering) uses the Python standard
library. Includes a `pytest` test suite and standalone `benchmarks/` scripts.

## Technical Context

**Language/Version**: Python 3.12 (per existing `pyproject.toml`)

**Primary Dependencies**: `pymongo` (only runtime dependency — official
MongoDB driver, no reasonable stdlib substitute). Dev-only: `pytest`,
`mongomock` (or a real local Mongo via Docker) for integration tests.
Explicitly rejected to keep the dependency count minimal: `pydantic`
(replaced with stdlib `dataclasses` + hand-written validation),
`orjson` (replaced with stdlib `json`), `python-ulid` (replaced with a
~15-line stdlib ULID generator over `os.urandom` + monotonic timestamp).

**Storage**: Local durable buffer via stdlib `sqlite3` (WAL mode). Delivery
destination is MongoDB (per spec scope; other NoSQL backends are future work
behind the `SinkBackend` protocol, not built now).

**Testing**: `pytest` for unit + integration tests; integration tests
against MongoDB use `mongomock` by default (no external service required to
run the suite) with an optional real-MongoDB mode via env var for CI.

**Target Platform**: Any OS running Python 3.12 (Linux/macOS primary, library
is process-embedded, not a service).

**Project Type**: Single Python library (`src/agentlog/`), no frontend/API
service split.

**Performance Goals**: p99 `log_event()` call-site latency under 1ms at
5,000 events/sec sustained on one core (validated via
`benchmarks/bench_latency.py`); sustained throughput measured via
`benchmarks/bench_throughput.py`.

**Constraints**: Zero blocking network/database I/O on the calling thread;
default behavior never raises into caller code; local buffer bounded by a
configurable disk cap with oldest-first eviction.

**Scale/Scope**: Single-process embedded use; local buffer sized for
hundreds of thousands of pending events (bounded by `max_buffer_bytes`,
default 512MB).

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

- **I. Library-First**: PASS — feature is delivered as an importable package
  (`agentlog`) with internally cohesive modules (`buffer/`, `sink/`,
  `worker/`), each independently testable.
- **II. CLI Interface**: N/A-by-design — this is an embedded logging library,
  not a standalone tool; there is no user-facing CLI surface to expose (the
  public surface is the Python API in Section 8 of the spec/data-model).
  Documented here rather than silently skipped, per Governance.
- **III. Test-First (NON-NEGOTIABLE)**: PASS — plan requires tests written
  before implementation for every module (Phase 2 tasks will enforce
  red-green-refactor per module).
- **IV. Integration Testing**: PASS — buffer↔sink interaction and Mongo
  writes get integration tests (`mongomock` by default, real Mongo opt-in),
  satisfying "any code that talks to MongoDB requires an integration test."
- **V. Simplicity & Observability**: PASS — minimal-dependency mandate
  (this task) reinforces YAGNI; structured events and local counters
  (`_internal/metrics.py`) provide debuggability without adding an
  observability dependency.

No violations requiring Complexity Tracking.

## Project Structure

### Documentation (this feature)

```text
specs/001-agentlog-mongo-sink/
├── plan.md              # This file
├── research.md          # Phase 0 output
├── data-model.md         # Phase 1 output
├── quickstart.md         # Phase 1 output
├── contracts/            # Phase 1 output (public API contract)
└── tasks.md              # Phase 2 output (/speckit-tasks, not created here)
```

### Source Code (repository root)

```text
src/agentlog/
├── __init__.py            # public API re-exports: configure, log_event, span, traced, flush
├── config.py               # Config dataclass, configure()
├── models.py                # LogEvent dataclass, EventKind enum, validation
├── context.py                # contextvars for trace_id/span stack
├── api.py                    # log_event(), span(), traced()
├── buffer/
│   ├── __init__.py
│   ├── base.py                # BufferBackend Protocol
│   └── sqlite_buffer.py       # durable local queue (WAL mode) + crash recovery
├── worker/
│   ├── __init__.py
│   ├── flush_worker.py        # background thread: batch, retry/backoff, circuit breaker
│   └── lifecycle.py            # atexit / signal handlers
├── sink/
│   ├── __init__.py
│   ├── base.py                 # SinkBackend Protocol
│   └── mongo_sink.py            # pymongo wrapper, bulk insert, index setup
├── serialization.py             # stdlib-json sanitize_event(), ULID generation
├── errors.py                     # exception types
└── _internal/
    └── metrics.py                 # local counters (queued/flushed/failed/dropped)

tests/
├── unit/            # models, serialization, context, config — no I/O
├── integration/     # sqlite_buffer (real file I/O), mongo_sink (mongomock/real Mongo)
└── contract/        # public API surface (api.py) behavior contracts

benchmarks/
├── bench_throughput.py
└── bench_latency.py
```

**Structure Decision**: Single-project Python library layout (Option 1),
rooted at `src/agentlog/` per existing `pyproject.toml` package. Tests split
into `unit` (no I/O, fast), `integration` (real SQLite files + mongomock/real
Mongo), and `contract` (public API behavior), matching Constitution
Principles III/IV. `benchmarks/` kept as standalone scripts (not part of the
pytest suite) matching the spec's Section 10 benchmarking plan.

## Complexity Tracking

*No constitution violations — table not needed.*
