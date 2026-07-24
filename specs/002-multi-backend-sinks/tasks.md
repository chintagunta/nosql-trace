---

description: "Task list for Multi-Backend NoSQL Sink Support"
---

# Tasks: Multi-Backend NoSQL Sink Support

**Input**: Design documents from `/specs/002-multi-backend-sinks/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/public-api.md, quickstart.md

**Tests**: Included per user story (consistent with 001 — tests were explicitly requested for this project).

**Organization**: Tasks grouped by user story (spec.md priorities: US1=P1, US2=P2, US3=P3).

## Format: `[ID] [P?] [Story] Description`

## Path Conventions

Extends the existing `src/nosqlsink/`, `tests/{unit,integration,contract}/` layout from 001 — no new top-level directories.

---

## Phase 1: Setup

- [X] T001 Add `boto3` to `dependencies` and `moto` to the dev dependency group in `pyproject.toml`; run `uv sync`
- [X] T002 [P] Update `pyproject.toml` description to reflect multi-backend scope (no longer Mongo-only)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Backend-selection plumbing every user story depends on

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [X] T003 Extend `Config` in `src/nosqlsink/config.py`: add `backend` (`"mongodb"`/`"dynamodb"`, default `"mongodb"`), `dynamo_table_name`, `dynamo_region`, `dynamo_endpoint_url` fields; apply backend-aware `max_field_bytes`/`max_doc_bytes` defaults (per data-model.md) when the caller didn't override them; validate in `__post_init__` per FR-008 (invalid `backend` value, missing `mongo_uri`/`db_name` for `"mongodb"`, missing `dynamo_table_name` for `"dynamodb"`)
- [X] T004 [P] Add a `max_batch_size` attribute to `MongoSink` (`src/nosqlsink/sink/mongo_sink.py`, defaults to `Config.batch_size`) so sinks can advertise their own delivery batch cap
- [X] T005 Update `FlushWorker._flush_once()` in `src/nosqlsink/worker/flush_worker.py` to pop at most `self._sink.max_batch_size` rows instead of always `self._config.batch_size` (depends on T004)
- [X] T006 Update `configure()` in `src/nosqlsink/config.py` to dispatch to `MongoSink` or `DynamoSink` based on `new_config.backend` (depends on T003; forward-references `DynamoSink` from T010, import locally inside the function as already done for other sink/buffer imports)

**Checkpoint**: Foundation ready — user story implementation can now begin

---

## Phase 3: User Story 1 - Point instrumentation at DynamoDB instead of MongoDB (Priority: P1) 🎯 MVP

**Goal**: Same `log_event()`/`span()`/`traced()`/`flush()` calls durably buffer and deliver to DynamoDB when `backend="dynamodb"`, with the same crash-recovery, retry, and dedup guarantees as the MongoDB backend.

**Independent Test**: Configure with `backend="dynamodb"` (moto in tests), log events including a crash-and-recover sequence, confirm all events land in the table with no duplicates/gaps, using unchanged calling code.

### Tests for User Story 1 ⚠️

- [X] T007 [P] [US1] Unit test `Config` backend-aware defaults: `backend="mongodb"` keeps 512KB/64KB defaults, `backend="dynamodb"` gets the smaller Dynamo-safe defaults from data-model.md, explicit overrides win over either default, in `tests/unit/test_config_backend_selection.py`
- [X] T008 [P] [US1] Integration test `DynamoSink` (moto): `write()` correctly sub-batches >25 events into multiple `batch_write_item` calls, retries `UnprocessedItems`, a retried delivery of an already-written event overwrites without creating a duplicate item, `ensure_indexes()`/table-check is idempotent, in `tests/integration/test_dynamo_sink.py`
- [X] T009 [US1] Contract test: `configure(backend="dynamodb")` + `log_event()` end-to-end (moto) — event appears in the fake table after `flush()`; an oversized payload is truncated/dropped per Dynamo's (not Mongo's) default limits; no exception raised on delivery failure, in `tests/contract/test_api_dynamo_backend.py`

### Implementation for User Story 1

- [X] T010 [US1] Implement `DynamoSink` in `src/nosqlsink/sink/dynamo_sink.py`: boto3 `resource("dynamodb")` client (respecting `dynamo_region`/`dynamo_endpoint_url`), `LogEvent`→item mapping, `write()` splitting into ≤25-item `batch_write_item` sub-batches with `UnprocessedItems` retry, error classification (throttling/unprocessed → transient `DeliveryError`; validation/access-denied/resource-not-found → permanent `DeliveryError`), `ensure_indexes()` as a table-existence check (no-op if present), `max_batch_size = min(config.batch_size, 25)` (depends on T003)
- [X] T011 [US1] Wire `DynamoSink` into the `configure()` backend dispatch in `src/nosqlsink/config.py` (depends on T006, T010)
- [X] T012 [US1] Run the full User Story 1 test suite (T007-T009) against the implementation and fix any gaps; confirm buffer/worker/lifecycle code required zero changes beyond the `max_batch_size` wiring from T005 (validates FR-002/FR-009)

**Checkpoint**: User Story 1 fully functional and independently testable/deliverable as MVP for this feature

---

## Phase 4: User Story 2 - Use a MongoDB-API-compatible database with no code change (Priority: P2)

**Goal**: The existing `MongoSink` works against DocumentDB/Cosmos DB Mongo API/FerretDB via `mongo_uri` alone, degrading gracefully if a flavor doesn't support a specific index option.

**Independent Test**: Point `mongo_uri` at a Mongo-API-compatible instance (or simulate an unsupported-index error against mongomock); confirm delivery succeeds and `ensure_indexes()` doesn't hard-fail configuration on an unsupported option.

### Tests for User Story 2 ⚠️

- [X] T013 [US2] Unit test `MongoSink.ensure_indexes()`: when a simulated index-creation call raises (representing an unsupported option on a Mongo-compatible flavor), `ensure_indexes()` does not raise, and the gap is recorded via `_internal/metrics.py`, in `tests/unit/test_mongo_sink_index_tolerance.py`

### Implementation for User Story 2

- [X] T014 [US2] Update `MongoSink.ensure_indexes()` in `src/nosqlsink/sink/mongo_sink.py` to catch a per-index creation error individually (not abort the whole method), increment a metrics counter for the skipped index, and continue with the remaining indexes (FR-007)
- [X] T015 [US2] Finalize the Mongo-flavor compatibility validation steps already drafted in `specs/002-multi-backend-sinks/quickstart.md` (confirm they reflect T014's actual behavior)

**Checkpoint**: User Stories 1 and 2 both work independently

---

## Phase 5: User Story 3 - Explicit backend selection with clear validation errors (Priority: P3)

**Goal**: An invalid `backend` value or a missing backend-required setting fails immediately at `configure()` time with a message naming the problem — never discovered later via a silent delivery failure.

**Independent Test**: Call `configure()` with an invalid `backend` string, and separately with `backend="dynamodb"` but no `dynamo_table_name`; confirm both fail immediately with a message naming the specific problem.

### Tests for User Story 3 ⚠️

- [X] T016 [US3] Unit test: `configure(backend="not_a_backend")` raises `ConfigurationError` naming the invalid value and the two supported options, in `tests/unit/test_config_backend_selection.py` (same file as T007 — add new test functions, not a new file)
- [X] T017 [US3] Unit test: `configure(backend="dynamodb")` with no `dynamo_table_name` raises `ConfigurationError` naming `dynamo_table_name` as missing, in the same file as T016

### Implementation for User Story 3

- No additional implementation — the validation these tests exercise was built in Foundational task T003. This phase exists to give the validation contract (FR-008) its own explicit test coverage and independent-test story, per spec.md User Story 3.

**Checkpoint**: All three user stories independently functional

---

## Phase 6: Polish & Cross-Cutting Concerns

- [X] T018 [P] Update `README.md`: document the `backend` selector, DynamoDB configuration options, and Mongo-flavor compatibility notes alongside the existing MongoDB-only content
- [X] T019 [P] Confirm `benchmarks/bench_latency.py`/`bench_throughput.py` results are unaffected by this feature (backend selection happens once at `configure()` time, not per-call) — rerun and note results in `research.md` if they regress
- [X] T020 Run `specs/002-multi-backend-sinks/quickstart.md` manual validation end-to-end (DynamoDB via moto/local DynamoDB, Mongo-flavor validation where an instance is available) and record results
- [X] T021 Full-suite pass: `uv run pytest tests/` all green; mark all tasks in this file `[X]`

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies
- **Foundational (Phase 2)**: Depends on Setup — BLOCKS all user stories
- **User Story 1 (Phase 3)**: Depends on Foundational only — this feature's MVP
- **User Story 2 (Phase 4)**: Depends on Foundational only — independent of US1 (touches `mongo_sink.py`, not `dynamo_sink.py`)
- **User Story 3 (Phase 5)**: Depends on Foundational only (specifically T003) — independent of US1/US2, mostly test-only
- **Polish (Phase 6)**: Depends on all three user stories being complete

### Parallel Opportunities

- T001-T002 in parallel.
- T004 can start alongside T003 (different files); T005 depends on T004; T006 depends on T003 and (for the Dynamo branch) T010.
- US1 test tasks T007/T008 in parallel; T009 follows.
- US2 and US3 phases can be developed in parallel by different people once Foundational is done — US2 touches `mongo_sink.py`, US3 is test-only against existing `config.py` validation.
- T018-T019 in Polish run in parallel.

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1: Setup
2. Phase 2: Foundational
3. Phase 3: User Story 1 (DynamoDB backend)
4. **STOP and VALIDATE**: run `tests/contract/test_api_dynamo_backend.py` + manual quickstart DynamoDB steps
5. This is the MVP for this feature: durable, crash-safe logging to either MongoDB or DynamoDB, selected at `configure()` time

### Incremental Delivery

1. Setup + Foundational → backend-selection plumbing ready
2. US1 (DynamoDB) → test independently → MVP for this feature
3. US2 (Mongo-flavor compatibility) → test independently → broadens reach with near-zero new code
4. US3 (validation errors) → test independently → polish on configuration UX
5. Polish (README, benchmarks confirmation, full-suite validation)

## Notes

- No changes to `LogEvent`, buffer schema, or the public `log_event`/`span`/`traced`/`flush` API — this feature is additive only, per FR-009.
- Coordinate on `tests/unit/test_config_backend_selection.py` across T007/T016/T017 — same file, add functions rather than rewriting.
- Tests written and confirmed failing before their corresponding implementation task, per Constitution Principle III.
