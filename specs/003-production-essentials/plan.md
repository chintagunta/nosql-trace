# Implementation Plan: Production Essentials (Identity, Cost Tracking, Health/Replay, SDK Auto-Instrumentation)

**Branch**: `003-production-essentials` | **Date**: 2026-07-22 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/003-production-essentials/spec.md`

## Summary

Bundle four P0/P0.5 roadmap items into one feature: (1) first-class
`session_id`/`user_id`/`tenant_id`/`workflow_id` identity fields on
`LogEvent`, propagated via a new `trace()` context manager and indexed
per-backend (Mongo compound index, Dynamo GSI); (2) a `log_llm()` helper
storing a protected `LLMUsage` sub-schema that the existing size-guardrail
truncation logic never touches; (3) public `trace_health()` /
`replay()` / `replay_errors()` / `export_dead_letters()` functions wrapping
the dead-letter table and metrics counters that already exist internally;
(4) opt-in `trace_<sdk>()` auto-instrumentation decorators for seven
LLM/agent SDKs, shipped as separate installable extras so the base library
gains zero new runtime dependencies. All four reuse existing pipeline
primitives (`log_event()`, `sanitize_event()`, `SQLiteBuffer`,
`FlushWorker`, `Metrics`) rather than introducing parallel code paths.

## Technical Context

**Language/Version**: Python 3.12 (unchanged from 001/002)

**Primary Dependencies**: No new *required* dependencies — `pymongo` and
`boto3` remain the only always-installed dependencies. New *optional*
dependencies, one per SDK integration, declared as
`[project.optional-dependencies]` extras: `openai`, `anthropic`,
`langchain`, `crewai`, `agno`, `llama-index`, `pydantic-ai` (exact PyPI
package names resolved in research.md/tasks.md per SDK).

**Storage**: Local durable buffer unchanged (`sqlite3`, from 001) — no new
tables. The existing `pending_logs`/`dead_letter` tables gain no new
columns; identity fields and `llm_usage` travel inside the existing
`payload` BLOB (serialized `LogEvent`), same as every other field.

**Testing**: `pytest`, extending 001/002's suite. SDK integrations are
tested against each SDK's official test doubles/mocked clients (e.g.
`openai`'s test fixtures) where available, falling back to a hand-rolled
fake client object exposing only the minimal surface `trace_<sdk>()`
wraps — no live API calls in the default test run, mirroring 001/002's
mongomock/moto convention.

**Target Platform**: Unchanged from 001/002.

**Project Type**: Single Python library, extending `src/nosql_trace/`.

**Performance Goals**: Same call-site latency/throughput targets as
001/002 (p99 <1ms @ 5k events/sec) for `log_event()`/`log_llm()`/`trace()`
entry — identity-field and `llm_usage` handling add a handful of
dict/dataclass field assignments per event, not a new pipeline stage.
`trace_health()`/`replay()`/`export_dead_letters()` are operator-invoked,
not hot-path, so no specific latency target applies to them.

**Constraints**: DynamoDB GSI creation via `update_table` is asynchronous
(index enters `CREATING` status) — `ensure_indexes()` cannot guarantee the
new tenant/session GSI is immediately queryable right after `configure()`
returns; this is documented behavior (research.md), not a defect.
`llm_usage` must survive `sanitize_event()` untouched even when the
overall event is large enough to trigger the existing per-document drop
(`_dropped` path) — the per-document drop only clears `input`/`output`,
never `llm_usage`, so this falls out of the existing code shape rather
than requiring a new guard.

**Scale/Scope**: Same single-process embedded scope as 001/002. Seven SDK
integrations are independent, single-file modules under a new
`integrations/` subpackage — none are imported by
`nosql_trace/__init__.py`, so the base package's import graph and
dependency footprint are unaffected by how many integrations exist.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

- **I. Library-First**: PASS — every new piece (identity fields, `log_llm()`,
  health/replay functions, each `integrations/*.py` module) is a
  self-contained, independently testable addition to the existing library;
  no new script/notebook-only logic.
- **II. CLI Interface**: N/A-by-design, same justification as 001/002
  (embedded library, no CLI surface — this feature adds no new I/O
  boundary that would need one).
- **III. Test-First (NON-NEGOTIABLE)**: PASS — tests written before
  implementation for identity-field propagation/indexing, `LLMUsage`
  truncation-exemption, `trace_health()`/`replay()`/`replay_errors()`/
  `export_dead_letters()`, and each `trace_<sdk>()` integration.
- **IV. Integration Testing**: PASS — Mongo/Dynamo index creation is
  covered by mongomock/moto integration tests (extending 002's existing
  ones); each SDK integration gets an integration test against that SDK's
  own test doubles or a minimal fake client.
- **V. Simplicity & Observability**: PASS — reuses 001's buffer/worker/
  dead-letter machinery and 002's per-backend sink pattern unchanged;
  `log_llm()` and `trace()` are thin wrappers over `log_event()`, not
  parallel pipelines (research.md); SDK integrations are opt-in extras,
  not bundled into the default install.

No violations requiring Complexity Tracking.

## Project Structure

### Documentation (this feature)

```text
specs/003-production-essentials/
├── plan.md              # This file
├── research.md          # Phase 0 output
├── data-model.md         # Phase 1 output
├── quickstart.md         # Phase 1 output
├── contracts/            # Phase 1 output (updated public API contract)
└── tasks.md              # Phase 2 output (/speckit-tasks, not created here)
```

### Source Code (repository root)

```text
src/nosql_trace/
├── models.py                  # MODIFIED: LogEvent gains session_id/user_id/tenant_id/
│                                #   workflow_id/llm_usage; new LLMUsage dataclass
├── context.py                  # MODIFIED: new contextvars for the four identity fields
├── api.py                      # MODIFIED: new trace() context manager, log_llm(),
│                                #   trace_health(), replay(), replay_errors(),
│                                #   export_dead_letters(); log_event()/span() read
│                                #   identity contextvars
├── serialization.py             # MODIFIED: dumps_event/loads_event round-trip
│                                #   LLMUsage; sanitize_event() untouched in shape
│                                #   (still only truncates input/output by name)
├── config.py                   # UNCHANGED
├── errors.py                    # UNCHANGED
├── buffer/
│   ├── base.py                   # MODIFIED: BufferBackend protocol gains
│   │                                #   dead_letter_snapshot()/requeue_dead_letters()/
│   │                                #   oldest_pending_age_s()
│   └── sqlite_buffer.py             # MODIFIED: implements the three new methods
├── sink/
│   ├── mongo_sink.py               # MODIFIED: ensure_indexes() adds tenant/session
│   │                                  #   compound index
│   └── dynamo_sink.py               # MODIFIED: ensure_indexes() adds tenant/session
│                                      #   GSI via update_table, tolerant of
│                                      #   ResourceInUseException
├── worker/flush_worker.py       # UNCHANGED (replay() reuses existing flush_now())
├── _internal/metrics.py         # UNCHANGED (reused as-is via snapshot())
└── integrations/                # NEW subpackage, none imported by __init__.py
    ├── __init__.py                 # NEW: empty/marker only
    ├── openai.py                   # NEW: trace_openai()
    ├── anthropic.py                 # NEW: trace_anthropic()
    ├── langchain.py                 # NEW: trace_langchain()
    ├── crewai.py                    # NEW: trace_crewai()
    ├── agno.py                      # NEW: trace_agno()
    ├── llamaindex.py                 # NEW: trace_llamaindex()
    └── pydanticai.py                 # NEW: trace_pydanticai()

tests/
├── unit/
│   ├── test_identity_context.py        # NEW
│   ├── test_llm_usage_truncation.py     # NEW
│   └── test_health_snapshot.py          # NEW
├── integration/
│   ├── test_mongo_identity_index.py     # NEW
│   ├── test_dynamo_identity_gsi.py      # NEW (moto-backed)
│   ├── test_dead_letter_replay.py       # NEW
│   └── integrations/
│       ├── test_trace_openai.py           # NEW
│       ├── test_trace_anthropic.py        # NEW
│       ├── test_trace_langchain.py        # NEW
│       ├── test_trace_crewai.py           # NEW
│       ├── test_trace_agno.py             # NEW
│       ├── test_trace_llamaindex.py       # NEW
│       └── test_trace_pydanticai.py       # NEW
└── contract/
    └── test_api_production_essentials.py  # NEW (end-to-end via trace()/log_llm()/
                                             #   trace_health()/replay())

pyproject.toml                    # MODIFIED: [project.optional-dependencies] extras
```

**Structure Decision**: Extends the existing single-project layout from
001/002 — no new top-level directories except `src/nosql_trace/integrations/`
and its mirrored `tests/integration/integrations/` test directory. All
other changes are modifications to existing modules, keeping the four
sub-features (identity, cost tracking, health/replay, SDK instrumentation)
additive rather than restructuring the core buffer/worker/sink pipeline
that 001/002 already established.

## Complexity Tracking

*No constitution violations — table not needed.*
