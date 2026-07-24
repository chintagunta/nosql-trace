---

description: "Task list for Production Essentials (Identity, Cost Tracking, Health/Replay, SDK Auto-Instrumentation)"
---

# Tasks: Production Essentials

**Input**: Design documents from `/specs/003-production-essentials/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/public-api.md, quickstart.md

**Tests**: Included per user story (consistent with 001/002 — Constitution Principle III, Test-First, is NON-NEGOTIABLE for this project).

**Organization**: Tasks grouped by user story (spec.md priorities: US1=P1, US2=P1, US3=P2, US4=P3).

## Format: `[ID] [P?] [Story] Description`

## Path Conventions

Extends the existing `src/nosql_trace/`, `tests/{unit,integration,contract}/` layout from 001/002, adding one new subpackage `src/nosql_trace/integrations/` and its mirrored `tests/integration/integrations/` directory.

---

## Phase 1: Setup

- [X] T001 Add `[project.optional-dependencies]` extras to `pyproject.toml` for each SDK integration (`openai`, `anthropic`, `langchain`, `crewai`, `agno`, `llama-index`, `pydantic-ai`), each pinned to that SDK's current stable major version; confirm base `dependencies` list is unchanged
- [X] T002 [P] Update `pyproject.toml` description to mention identity/cost tracking and SDK auto-instrumentation alongside the existing multi-backend description

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: None required — each user story below adds distinct dataclass fields, contextvars, or buffer methods in files not contended by another story. Skipping a dedicated Foundational phase (per the pattern already established in 002's Phase 5) rather than inventing shared prerequisite work that doesn't exist.

**Checkpoint**: Foundation ready — user story implementation can begin immediately after Setup

---

## Phase 3: User Story 1 - Identity-Scoped Tracing (Priority: P1) 🎯 MVP

**Goal**: `trace()` context manager sets `session_id`/`user_id`/`tenant_id`/`workflow_id`, propagated to every event in the trace and stored as top-level, backend-indexed fields.

**Independent Test**: Start a trace with all four identity fields set, flush, confirm the stored record has them at the top level and that a `tenant_id`+`session_id` query is answered via an index, not a full scan.

### Tests for User Story 1 ⚠️

- [X] T003 [P] [US1] Unit test new identity contextvars (get/set/reset for `session_id`/`user_id`/`tenant_id`/`workflow_id`) in `tests/unit/test_identity_context.py`
- [X] T004 [P] [US1] Unit test `trace()` context manager: sets identity fields + `trace_id` for the `with` block; nested `log_event()`/`span()` calls inherit them; explicit kwargs on `log_event()`/`span()` override the ambient context value; fields are absent/None when `trace()` is not used, in `tests/unit/test_identity_context.py` (same file as T003, add functions)
- [X] T005 [P] [US1] Integration test (mongomock): `MongoSink.ensure_indexes()` creates a compound index on `(tenant_id, session_id, ts)`, in `tests/integration/test_mongo_identity_index.py`
- [X] T006 [P] [US1] Integration test (moto): `DynamoSink.ensure_indexes()` calls `update_table` to add a `tenant_id`/`session_id` GSI, and is idempotent (tolerates `ResourceInUseException` on a second `configure()` call), in `tests/integration/test_dynamo_identity_gsi.py`
- [X] T007 [US1] Contract test: `with trace(tenant_id=..., user_id=..., session_id=..., workflow_id=...): log_event(...)` end-to-end — stored record has all four fields at the top level (not nested in `metadata`); a trace with no identity fields stores them as absent/None without error, in `tests/contract/test_api_production_essentials.py`

### Implementation for User Story 1

- [X] T008 [US1] Add `session_id`, `user_id`, `tenant_id`, `workflow_id` optional fields to `LogEvent` in `src/nosql_trace/models.py`; include them in `to_mongo_doc()`
- [X] T009 [P] [US1] Add `_session_id`/`_user_id`/`_tenant_id`/`_workflow_id` contextvars and matching `get_*`/`set_*`/`reset_*` functions to `src/nosql_trace/context.py`, mirroring the existing `_current_trace_id` pattern (depends on nothing; parallel to T008 since different file)
- [X] T010 [US1] Add `trace()` context manager to `src/nosql_trace/api.py`: sets all four identity contextvars (and `trace_id`, generating one via `generate_ulid()` if not supplied) for the `with` block, resetting on exit (depends on T009)
- [X] T011 [US1] Update `log_event()` and `span()` in `src/nosql_trace/api.py` to read identity fields from context (via T009's getters) when not passed explicitly as kwargs, same precedence rule already used for `trace_id` (depends on T008, T009)
- [X] T012 [US1] Add `(tenant_id, session_id, ts)` to `MongoSink.ensure_indexes()`'s existing tolerant `index_specs` list in `src/nosql_trace/sink/mongo_sink.py` (depends on T008)
- [X] T013 [US1] Add GSI creation (partition key `tenant_id`, sort key `session_id`) to `DynamoSink.ensure_indexes()` in `src/nosql_trace/sink/dynamo_sink.py` via `update_table`, catching and ignoring `ResourceInUseException` (depends on T008)
- [X] T014 [US1] Run the full User Story 1 test suite (T003-T007) against the implementation and fix any gaps

**Checkpoint**: User Story 1 fully functional and independently testable/deliverable as MVP for this feature

---

## Phase 4: User Story 2 - LLM Token & Cost Tracking (Priority: P1)

**Goal**: `log_llm()` records model/provider/token/latency/cost data in a structured `LLMUsage` sub-schema that the existing size-guardrail truncation never touches.

**Independent Test**: Call `log_llm()` with an oversized `output` payload; confirm `output` is truncated per existing behavior while every `llm_usage` field survives intact.

### Tests for User Story 2 ⚠️

- [X] T015 [P] [US2] Unit test: `sanitize_event()` truncates an oversized `input`/`output` on an event that also has `llm_usage` set, and `llm_usage` is untouched (all fields present, unmodified) after truncation; same for the per-document drop path (`input`/`output` cleared, `llm_usage` still intact), in `tests/unit/test_llm_usage_truncation.py`
- [X] T016 [P] [US2] Unit test: `dumps_event()`/`loads_event()` round-trip an event with `llm_usage` set — the reloaded event's `llm_usage` is an `LLMUsage` instance (not a bare dict) with identical field values, in `tests/unit/test_llm_usage_truncation.py` (same file as T015, add function)
- [X] T017 [US2] Contract test: `log_llm(model=..., provider=..., prompt_tokens=..., completion_tokens=..., total_tokens=..., latency=..., cost=..., output=<oversized>)` end-to-end — stored record's `output` is truncated, `llm_usage` is complete; a `log_llm()` call omitting optional fields (e.g. no `cost`) stores successfully without error, in `tests/contract/test_api_production_essentials.py` (same file as T007, add functions)

### Implementation for User Story 2

- [X] T018 [US2] Add `LLMUsage` dataclass (`model`, `provider`, `prompt_tokens`, `completion_tokens`, `total_tokens`, `latency`, `cost`) and an `llm_usage: LLMUsage | None` field to `LogEvent` in `src/nosql_trace/models.py`; include `llm_usage` (as a nested dict via `asdict()`) in `to_mongo_doc()` when set
- [X] T019 [US2] Update `dumps_event()`/`loads_event()` in `src/nosql_trace/serialization.py` to reconstruct `llm_usage` as an `LLMUsage` instance on load, mirroring the existing special-case handling for `kind`/`ts` (depends on T018)
- [X] T020 [US2] Extract the shared sanitize → buffer-push → fail-silently body of `log_event()` in `src/nosql_trace/api.py` into a small internal helper, then add `log_llm()` calling that helper with `kind=EventKind.LLM_CALL` and a constructed `LLMUsage` (depends on T018; confirm `sanitize_event()`'s truncation loop is untouched — it only ever inspects `("input", "output")` by name, so `llm_usage` is exempt with no further code change per research.md)
- [X] T021 [US2] Run the full User Story 2 test suite (T015-T017) against the implementation and fix any gaps

**Checkpoint**: User Stories 1 and 2 both work independently

---

## Phase 5: User Story 3 - Operational Health & Dead-Letter Replay (Priority: P2)

**Goal**: `trace_health()`, `replay()`, `replay_errors()`, and `export_dead_letters()` expose the existing dead-letter table and metrics counters via the public API.

**Independent Test**: Force a permanent delivery failure, confirm `trace_health()` reports it, `export_dead_letters()` returns it, `replay()` redelivers it exactly once and removes it from the dead-letter store.

### Tests for User Story 3 ⚠️

- [X] T022 [P] [US3] Unit test `SQLiteBuffer.oldest_pending_age_s()` (returns `None` on an empty buffer, correct age otherwise) and `SQLiteBuffer.dead_letter_snapshot()` (returns dead-lettered rows without deleting them), in `tests/unit/test_health_snapshot.py`
- [X] T023 [US3] Integration test: force a permanent `DeliveryError` so an event lands in `dead_letter`; `trace_health()` reflects pending/failed/dead-lettered counts and oldest-event age; `export_dead_letters()` returns the record with its failure reason and does not remove it; `replay()` requeues and redelivers it exactly once (verified via a fake sink counting writes) and it no longer appears in `export_dead_letters()` afterward, in `tests/integration/test_dead_letter_replay.py`
- [X] T024 [US3] Integration test: with one dead-lettered event from a validation-classified failure and one from a delivery-classified failure, `replay_errors()` only replays the error-classified subset, in `tests/integration/test_dead_letter_replay.py` (same file as T023, add function)

### Implementation for User Story 3

- [X] T025 [US3] Add `dead_letter_snapshot()`, `requeue_dead_letters(ids=None, *, only_errors=False)`, and `oldest_pending_age_s()` to `SQLiteBuffer` in `src/nosql_trace/buffer/sqlite_buffer.py`: snapshot reads `dead_letter` rows read-only; requeue moves matching rows back into `pending_logs` with `attempts` reset to 0 (`INSERT OR IGNORE` on `id` for dedup) and deletes them from `dead_letter`; oldest-age computes from `MIN(created_at)` in `pending_logs`
- [X] T026 [P] [US3] Add the three new method signatures to the `BufferBackend` Protocol in `src/nosql_trace/buffer/base.py`
- [X] T027 [US3] Add `trace_health()`, `replay()`, `replay_errors()`, and `export_dead_letters()` to `src/nosql_trace/api.py`: `trace_health()` combines `Metrics.snapshot()` with `buffer.size()`/`oldest_pending_age_s()`/dead-letter count; `replay()`/`replay_errors()` call `requeue_dead_letters()` then `runtime.worker.flush_now()`; `export_dead_letters()` calls `dead_letter_snapshot()` directly (depends on T025)
- [X] T028 [US3] Run the full User Story 3 test suite (T022-T024) against the implementation and fix any gaps

**Checkpoint**: User Stories 1, 2, and 3 all work independently

---

## Phase 6: User Story 4 - Zero-Code-Change SDK Instrumentation (Priority: P3)

**Goal**: `trace_<sdk>()` decorators auto-instrument seven LLM/agent SDKs as opt-in extras, with zero impact on the base install.

**Independent Test**: Install only the `[openai]` extra, apply `trace_openai()`, make a call, confirm it's traced with no manual `log_event()`/`log_llm()` call and that importing the base library without any extras still works.

**Note**: Depends on User Story 1 (`trace()`/identity propagation) and User Story 2 (`log_llm()`) being complete, since every integration records via `log_llm()` wrapped in `span()` (spec.md, research.md).

### Tests for User Story 4 ⚠️

- [X] T029 [US4] Unit test: importing `nosql_trace` (no extras installed) succeeds and does not import any of the seven SDK modules; importing `nosql_trace.integrations.openai` without `openai` installed raises `ConfigurationError` naming `pip install nosql_trace[openai]` (and equivalent for one other integration, e.g. `anthropic`, as a representative sample), in `tests/unit/test_integrations_missing_extra.py`
- [X] T030 [P] [US4] Integration test `trace_openai()` against a fake/mocked OpenAI client: wrapped `chat.completions.create()` call records an `LLM_CALL` event with model/provider/tokens/latency populated, no manual `log_event()`/`log_llm()` call; the original return value and a simulated exception both pass through unchanged, in `tests/integration/integrations/test_trace_openai.py`
- [X] T031 [P] [US4] Integration test `trace_anthropic()`, same shape as T030, in `tests/integration/integrations/test_trace_anthropic.py`
- [X] T032 [P] [US4] Integration test `trace_langchain()`, same shape as T030, in `tests/integration/integrations/test_trace_langchain.py`
- [X] T033 [P] [US4] Integration test `trace_crewai()`, same shape as T030, in `tests/integration/integrations/test_trace_crewai.py`
- [X] T034 [P] [US4] Integration test `trace_agno()`, same shape as T030, in `tests/integration/integrations/test_trace_agno.py`
- [X] T035 [P] [US4] Integration test `trace_llamaindex()`, same shape as T030, in `tests/integration/integrations/test_trace_llamaindex.py`
- [X] T036 [P] [US4] Integration test `trace_pydanticai()`, same shape as T030, in `tests/integration/integrations/test_trace_pydanticai.py`
- [X] T037 [US4] Integration test: nesting a `trace_openai()`-wrapped call inside a `trace_langchain()`-traced step produces two distinct, correctly parent/child-linked spans, not a duplicate top-level event, in `tests/integration/integrations/test_trace_openai.py` (same file as T030, add function)

### Implementation for User Story 4

- [X] T038 [US4] Create `src/nosql_trace/integrations/__init__.py` (empty marker, not importing any SDK module) and `src/nosql_trace/integrations/_common.py` with a shared `require_extra(sdk_name, package_name)` helper that attempts the SDK import and raises `ConfigurationError` naming `pip install nosql_trace[{sdk_name}]` on `ImportError`
- [X] T039 [P] [US4] Implement `trace_openai()` in `src/nosql_trace/integrations/openai.py`: wraps the narrowest call site (`chat.completions.create`) using `require_extra`, `span()`, and `log_llm()`, passing through return value/exceptions unchanged (depends on T038, and on US1/US2 being complete)
- [X] T040 [P] [US4] Implement `trace_anthropic()` in `src/nosql_trace/integrations/anthropic.py`, same shape as T039, wrapping `messages.create`
- [X] T041 [P] [US4] Implement `trace_langchain()` in `src/nosql_trace/integrations/langchain.py`, same shape as T039, wrapping the narrowest LangChain LLM-call integration point
- [X] T042 [P] [US4] Implement `trace_crewai()` in `src/nosql_trace/integrations/crewai.py`, same shape as T039, wrapping the narrowest CrewAI agent/task-run call site
- [X] T043 [P] [US4] Implement `trace_agno()` in `src/nosql_trace/integrations/agno.py`, same shape as T039, wrapping the narrowest Agno agent-run call site
- [X] T044 [P] [US4] Implement `trace_llamaindex()` in `src/nosql_trace/integrations/llamaindex.py`, same shape as T039, wrapping the narrowest LlamaIndex query/completion call site
- [X] T045 [P] [US4] Implement `trace_pydanticai()` in `src/nosql_trace/integrations/pydanticai.py`, same shape as T039, wrapping the narrowest PydanticAI agent-run call site
- [X] T046 [US4] Run the full User Story 4 test suite (T029-T037) against the implementation and fix any gaps

**Checkpoint**: All four user stories independently functional

---

## Phase 7: Polish & Cross-Cutting Concerns

- [X] T047 [P] Update `README.md`: document `trace()`, `log_llm()`, `trace_health()`/`replay()`/`replay_errors()`/`export_dead_letters()`, and the `integrations/` extras alongside existing content
- [X] T048 [P] Confirm `benchmarks/bench_latency.py`/`bench_throughput.py` results are unaffected by identity-field/`llm_usage` handling on the hot path; rerun and note results in `research.md` if they regress
- [X] T049 Run `specs/003-production-essentials/quickstart.md` manual validation end-to-end (all four stories)
- [X] T050 Full-suite pass: `uv run pytest tests/` all green; mark all tasks in this file `[X]`

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies
- **Foundational (Phase 2)**: None — skipped (see Phase 2 note)
- **User Story 1 (Phase 3)**: Depends on Setup only — this feature's MVP
- **User Story 2 (Phase 4)**: Depends on Setup only — independent of US1 (touches `models.py`/`serialization.py`/`api.py`, but different fields/functions than US1; both can proceed in parallel, coordinate on `models.py`/`api.py` edits)
- **User Story 3 (Phase 5)**: Depends on Setup only — fully independent of US1/US2 (touches `buffer/`, not `models.py`/`sink/`)
- **User Story 4 (Phase 6)**: Depends on User Story 1 AND User Story 2 being complete (every integration records via `trace()`-scoped `log_llm()`)
- **Polish (Phase 7)**: Depends on all four user stories being complete

### Parallel Opportunities

- T001-T002 in parallel.
- US1, US2, and US3 phases can be developed in parallel by different people once Setup is done, with light coordination on shared files (`models.py`, `api.py`) between US1 and US2.
- Within US1: T003/T004 (contextvars/trace() tests) and T005/T006 (index tests) in parallel; T009 (context.py) in parallel with T008 (models.py).
- Within US4: T039-T045 (the seven per-SDK implementations) are fully parallel — different files, no cross-dependencies — as are T030-T036 (the seven per-SDK tests).
- T047-T048 in Polish run in parallel.

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1: Setup
2. Phase 3: User Story 1 (identity fields)
3. **STOP and VALIDATE**: run `tests/contract/test_api_production_essentials.py` (US1 functions) + manual quickstart Story 1 steps
4. This is the MVP for this feature: queryable identity-scoped tracing

### Incremental Delivery

1. Setup → ready
2. US1 (identity fields) → test independently → MVP for this feature
3. US2 (LLM cost tracking) → test independently → can ship alongside or right after US1
4. US3 (health/replay) → test independently → operational nicety, no dependency on US1/US2
5. US4 (SDK auto-instrumentation) → test independently → requires US1+US2 done first
6. Polish (README, benchmarks confirmation, full-suite validation)

## Notes

- No changes to `configure()`'s signature, buffer schema (table structure), or existing `log_event`/`span`/`traced`/`flush` call sites beyond additive optional kwargs — this feature is additive only, per contracts/public-api.md.
- Coordinate on `tests/contract/test_api_production_essentials.py` across T007/T017 — same file, add functions rather than rewriting.
- Coordinate on `src/nosql_trace/models.py` and `src/nosql_trace/api.py` across US1 (T008, T010, T011) and US2 (T018, T020) — different fields/functions in the same files.
- Tests written and confirmed failing before their corresponding implementation task, per Constitution Principle III.
