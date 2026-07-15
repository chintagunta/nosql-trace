---

description: "Task list for agentlog: Durable Log Sink for Agentic Workflows"
---

# Tasks: agentlog — Durable Log Sink for Agentic Workflows

**Input**: Design documents from `/specs/001-agentlog-mongo-sink/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/public-api.md, quickstart.md

**Tests**: Explicitly requested by user ("build the application ... with minimal dependencies and benchmarks and tests") — test tasks are included per user story, TDD-style (write and confirm failing, then implement).

**Organization**: Tasks grouped by user story (spec.md priorities: US1=P1, US2=P2, US3=P1).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: US1 (durable capture + crash recovery), US2 (trace/span tree), US3 (size guardrails)

## Path Conventions

Single Python library project per plan.md: `src/agentlog/`, `tests/{unit,integration,contract}/`, `benchmarks/`.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Project initialization and dependency setup

- [X] T001 Create package skeleton per plan.md: `src/agentlog/` with `buffer/`, `worker/`, `sink/`, `_internal/` subpackages (each with `__init__.py`), plus `tests/unit/`, `tests/integration/`, `tests/contract/`, `benchmarks/` directories
- [X] T002 Update `pyproject.toml`: add runtime dependency `pymongo`; add dev dependency group with `pytest`, `mongomock`; set package `src` layout (`[tool.setuptools]`/`[tool.uv]` as appropriate for `uv`)
- [X] T003 [P] Add `pytest` config (`[tool.pytest.ini_options]` in `pyproject.toml`) pointing at `tests/`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Core types and interfaces every user story depends on

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [X] T004 [P] Implement exception types (`AgentLogError`, `ConfigurationError`, `DeliveryError`) in `src/agentlog/errors.py`
- [X] T005 [P] Implement `EventKind` enum and `LogEvent` dataclass with `__post_init__` validation (per data-model.md) in `src/agentlog/models.py`
- [X] T006 [P] Implement ULID generator (`generate_ulid()`) and plain JSON encode/decode helpers (`dumps_event`/`loads_event`, `default=str` for datetimes) in `src/agentlog/serialization.py`
- [X] T007 [P] Implement `BufferBackend` Protocol (`push`, `pop_batch`, `ack`, `requeue`, `size`, `enforce_cap`) in `src/agentlog/buffer/base.py`
- [X] T008 [P] Implement `SinkBackend` Protocol (`write`, `ensure_indexes`) in `src/agentlog/sink/base.py`
- [X] T009 [P] Implement local counters (queued/flushed/failed/dropped) in `src/agentlog/_internal/metrics.py`
- [X] T010 Implement `Config` dataclass (all fields per contracts/public-api.md) in `src/agentlog/config.py`, with a module-level singleton holder (no wiring to buffer/sink/worker yet — that's T020)

**Checkpoint**: Foundation ready — user story implementation can now begin

---

## Phase 3: User Story 1 - Durable capture and delivery to MongoDB (Priority: P1) 🎯 MVP

**Goal**: `log_event()` durably persists locally before delivery; events survive process crashes and reach MongoDB exactly once, without blocking the caller.

**Independent Test**: Configure against MongoDB (mongomock in tests), log events, kill the process before flush, start a fresh process against the same buffer path, confirm all events land in Mongo with no duplicates and no gaps.

### Tests for User Story 1 ⚠️

> Write these tests FIRST, confirm they FAIL before implementation

- [X] T011 [P] [US1] Unit test `LogEvent` validation (bad kind/status/empty name raise; valid event constructs) in `tests/unit/test_models.py`
- [X] T012 [P] [US1] Unit test ULID format/uniqueness and JSON round-trip of a `LogEvent` in `tests/unit/test_serialization.py`
- [X] T013 [P] [US1] Integration test `SQLiteBuffer`: push/pop_batch/ack/requeue, `dead_letter` move after `max_retries`, and crash-recovery scan (glob stale `buffer_*.db`, re-adopt rows) in `tests/integration/test_sqlite_buffer.py`
- [X] T014 [P] [US1] Integration test `MongoSink` (mongomock): `write()` inserts batch, duplicate `_id` on retry treated as success, `ensure_indexes()` is idempotent in `tests/integration/test_mongo_sink.py`
- [X] T015 [P] [US1] Integration test `FlushWorker`: success path acks, transient failure requeues + backoff, permanent failure routes to dead-letter, circuit breaker trips after N consecutive failures in `tests/integration/test_flush_worker.py`
- [X] T016 [US1] Contract test: `configure()` + `log_event()` end-to-end (mongomock) — event appears in the fake collection after `flush()`, no exception raised on delivery failure in `tests/contract/test_api_log_event.py`

### Implementation for User Story 1

- [X] T017 [US1] Implement `SQLiteBuffer` in `src/agentlog/buffer/sqlite_buffer.py`: WAL schema (`pending_logs`, `dead_letter`), `push`/`pop_batch`/`ack`/`requeue`/`size`/`enforce_cap`, per-process file naming (`buffer_{pid}.db`), startup recovery scan (depends on T005, T006, T007)
- [X] T018 [US1] Implement `MongoSink` in `src/agentlog/sink/mongo_sink.py`: module-level `MongoClient`, `write()` with `insert_many(ordered=False)` + duplicate-key-as-success handling, `ensure_indexes()` (depends on T005, T008)
- [X] T019 [US1] Implement `FlushWorker` in `src/agentlog/worker/flush_worker.py`: daemon thread loop (interval/size-triggered wake), batch pop→sink write→ack/requeue, transient-vs-permanent error classification, exponential backoff, consecutive-failure circuit breaker (depends on T017, T018)
- [X] T020 [US1] Implement lifecycle hooks in `src/agentlog/worker/lifecycle.py`: `atexit`/`SIGTERM`/`SIGINT` → bounded `worker.stop()`
- [X] T021 [US1] Implement `configure(**kwargs)` in `src/agentlog/config.py`: build `Config`, instantiate buffer/sink/worker, register lifecycle hooks, idempotent reconfigure (drain + restart) (depends on T010, T017, T018, T019, T020)
- [X] T022 [US1] Implement `log_event()` and `flush()` in `src/agentlog/api.py`: build `LogEvent`, push to buffer, `fail_silently` wrapping so no exception escapes to caller (depends on T021)
- [X] T023 [US1] Wire public re-exports (`configure`, `log_event`, `flush`, `EventKind`, `LogEvent`) in `src/agentlog/__init__.py`

**Checkpoint**: User Story 1 fully functional and independently testable/deliverable as MVP

---

## Phase 4: User Story 2 - Correlated trace/span tree (Priority: P2)

**Goal**: `span()`/`traced()` automatically link nested events into a reconstructable call tree via `trace_id`/`parent_span_id`.

**Independent Test**: Nest `span()` calls with `log_event()` inside the innermost block; confirm stored records' parent/trace links reconstruct the original nesting, and that an exception inside a span is recorded as `status="error"`.

### Tests for User Story 2 ⚠️

- [X] T024 [P] [US2] Unit test context stack (`_current_trace_id`, `_span_stack` push/pop, nested get/set) in `tests/unit/test_context.py`
- [X] T025 [US2] Contract test `span()`/`traced()` nesting: child event's `parent_span_id` matches outer span's `span_id`; exception inside `span()` yields `status="error"` and is re-raised in `tests/contract/test_api_span.py`

### Implementation for User Story 2

- [X] T026 [US2] Implement `context.py`: `contextvars.ContextVar` for `_current_trace_id` and `_span_stack`, helper get/push/pop functions
- [X] T027 [US2] Implement `span()` contextmanager in `src/agentlog/api.py`: push span id/trace id on enter, compute `duration_ms`/`status`/`error` on exit (including exception path, re-raising), log one event, pop on exit (depends on T026, T022)
- [X] T028 [US2] Implement `traced()` decorator in `src/agentlog/api.py` wrapping `span()`, defaulting `name` to the function's `__qualname__` (depends on T027)
- [X] T029 [US2] Update `log_event()` in `src/agentlog/api.py` to auto-fill `trace_id`/`parent_span_id` from context when not explicitly passed (depends on T026)

**Checkpoint**: User Stories 1 and 2 both work independently

---

## Phase 5: User Story 3 - Safe handling of oversized payloads (Priority: P1)

**Goal**: Oversized `input`/`output` never crash or block the caller; they are truncated or dropped per configured limits, with the fact recorded on the stored event.

**Independent Test**: Log an event with an oversized `output`; confirm no exception is raised, the calling thread isn't blocked on I/O, and the eventually-stored record shows truncation/drop metadata.

### Tests for User Story 3 ⚠️

- [X] T030 [P] [US3] Unit test `sanitize_event()`: field under limit passes through unchanged; field over `max_field_bytes` truncated with `metadata["_truncated"]`/`_original_bytes` set; doc still over `max_doc_bytes` after truncation drops `input`/`output` with `metadata["_dropped"]` set in `tests/unit/test_sanitize.py`
- [X] T031 [US3] Contract test: oversized `log_event()` call never raises and never blocks; resulting record (via mongomock after flush) carries the truncation/drop metadata in `tests/contract/test_api_guardrails.py`

### Implementation for User Story 3

- [X] T032 [US3] Implement `sanitize_event(event, config)` in `src/agentlog/serialization.py`: per-field byte-size check via JSON encoding, truncate + mark `_truncated`/`_original_bytes`; whole-doc size check, drop `input`/`output` + mark `_dropped` (depends on T006)
- [X] T033 [US3] Call `sanitize_event()` from `log_event()`/`span()` in `src/agentlog/api.py` before the event reaches `buffer.push()` (depends on T032, T022, T027)
- [X] T034 [US3] Implement `enforce_cap()` oldest-first eviction in `SQLiteBuffer` (`src/agentlog/buffer/sqlite_buffer.py`) plus `on_drop_callback` invocation wired through `Config`/`configure()` (depends on T017, T021)

**Checkpoint**: All three user stories independently functional

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: Benchmarks, docs, and final validation across all stories

- [X] T035 [P] Implement `benchmarks/bench_latency.py`: measure `log_event()` call-site p50/p95/p99 latency under increasing background load, isolating serialization cost from SQLite insert cost via separate timers
- [X] T036 [P] Implement `benchmarks/bench_throughput.py`: N concurrent threads emitting at a fixed rate for T seconds, measure sustained events/sec before `push()` latency degrades
- [X] T037 [P] Write `README.md` covering install (`uv add agentlog` once packaged), `configure()`/`log_event()`/`span()` quickstart usage, and a link to `specs/001-agentlog-mongo-sink/quickstart.md` for full validation steps
- [X] T038 Run `specs/001-agentlog-mongo-sink/quickstart.md` manual validation end-to-end (real or mongomock Mongo) and record results
- [X] T039 Full-suite pass: `uv run pytest tests/unit tests/contract tests/integration` all green; confirm p99 `log_event()` latency target (<1ms @ 5k events/sec) from T035, documenting the result in `research.md` if the bar isn't met

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies
- **Foundational (Phase 2)**: Depends on Setup — BLOCKS all user stories
- **User Story 1 (Phase 3)**: Depends on Foundational only — no dependency on US2/US3
- **User Story 2 (Phase 4)**: Depends on Foundational + US1's `log_event()`/`api.py` skeleton (T022) to extend
- **User Story 3 (Phase 5)**: Depends on Foundational + US1's `log_event()`/`span()` (T022, T027) to wrap with sanitization
- **Polish (Phase 6)**: Depends on all three user stories being complete

### User Story Dependencies

- **US1 (P1)**: Independently testable after Foundational; this is the MVP.
- **US2 (P2)**: Extends `api.py` from US1 (adds `span`/`traced`, augments `log_event`'s context auto-fill) — still independently testable (a caller can use `span()` without ever hitting oversized-payload logic).
- **US3 (P1)**: Extends `api.py`/`serialization.py` from US1 — independently testable via `log_event()` alone, without needing `span()`.

### Parallel Opportunities

- All Foundational `[P]` tasks (T004-T009) run in parallel — distinct files.
- All US1 test tasks (T011-T015) run in parallel; T016 depends on none of them directly but should follow them (TDD).
- All US1 model/protocol-adjacent implementation (T017, T018) can start in parallel once Foundational is done; T019 depends on both.
- US2 and US3 phases can be developed in parallel by different people once US1's T022/T027 exist, since they touch different concerns (context/span vs. sanitization) even though both edit `api.py` (coordinate on that file to avoid merge conflicts).
- T035-T037 in Polish run in parallel.

---

## Parallel Example: User Story 1

```bash
# Tests together:
Task: "Unit test LogEvent validation in tests/unit/test_models.py"
Task: "Unit test ULID/JSON round-trip in tests/unit/test_serialization.py"
Task: "Integration test SQLiteBuffer in tests/integration/test_sqlite_buffer.py"
Task: "Integration test MongoSink in tests/integration/test_mongo_sink.py"
Task: "Integration test FlushWorker in tests/integration/test_flush_worker.py"

# Implementation (buffer and sink independent of each other):
Task: "Implement SQLiteBuffer in src/agentlog/buffer/sqlite_buffer.py"
Task: "Implement MongoSink in src/agentlog/sink/mongo_sink.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1: Setup
2. Phase 2: Foundational (blocks everything)
3. Phase 3: User Story 1
4. **STOP and VALIDATE**: run `tests/contract/test_api_log_event.py` + manual quickstart step 1-3
5. This is a usable MVP: durable, crash-safe logging to MongoDB with no tracing tree and no guardrails yet

### Incremental Delivery

1. Setup + Foundational → foundation ready
2. US1 → test independently → MVP
3. US2 (trace/span tree) → test independently → richer debugging value
4. US3 (size guardrails) → test independently → safe-by-default for production agent payloads
5. Polish (benchmarks, docs, full-suite validation)

---

## Notes

- Runtime dependency footprint stays at `pymongo` only (per plan.md); all test tasks that touch Mongo use `mongomock` by default.
- Tests written and confirmed failing before their corresponding implementation task, per Constitution Principle III.
- Coordinate on `src/agentlog/api.py` between US2 and US3 work — both extend it; land US1's version of the file first.
- Stop at any checkpoint to validate a story independently before continuing.
