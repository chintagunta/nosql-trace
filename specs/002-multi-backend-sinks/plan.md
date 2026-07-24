# Implementation Plan: Multi-Backend NoSQL Sink Support

**Branch**: `002-multi-backend-sinks` | **Date**: 2026-07-08 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/002-multi-backend-sinks/spec.md`

## Summary

Add a `backend` selector to `configure()` (`"mongodb"` default, `"dynamodb"`
new) so the same `log_event()`/`span()`/`traced()`/`flush()` calls durably
buffer and deliver to either destination. New `DynamoSink` implements the
existing `SinkBackend` protocol against `boto3`; per-backend size guardrails
(64KB/512KB Mongo vs a smaller DynamoDB-safe default) are selected by
`Config` based on `backend`. MongoDB-API-compatible flavors (DocumentDB,
Cosmos DB Mongo API, FerretDB) need no new code — validated via
`quickstart.md` against the existing `MongoSink`, with `ensure_indexes()`
made tolerant of unsupported index options.

## Technical Context

**Language/Version**: Python 3.12 (unchanged from 001)

**Primary Dependencies**: New: `boto3` (AWS SDK, official DynamoDB client —
no reasonable stdlib substitute for AWS API signing/retries). Existing:
`pymongo`. Both are now optional at the code level (only the selected
backend's client is imported/constructed), but declared as regular
dependencies for v0.1 simplicity — see research.md for the "extra" vs
"always-installed" tradeoff.

**Storage**: Local durable buffer unchanged (stdlib `sqlite3`, from 001).
Delivery destination is now selectable: MongoDB (+ wire-compatible flavors)
or AWS DynamoDB.

**Testing**: `pytest`, extending 001's suite. DynamoDB integration tests use
`moto` (the DynamoDB equivalent of `mongomock` — an in-process fake, dev-only
dependency) by default; a real-AWS opt-in path mirrors 001's real-Mongo
opt-in pattern.

**Target Platform**: Unchanged from 001.

**Project Type**: Single Python library, extending `src/nosqlsink/`.

**Performance Goals**: Same call-site latency/throughput targets as 001
(p99 <1ms @ 5k events/sec) — backend selection happens once at `configure()`
time, not per-call, so it doesn't add hot-path cost.

**Constraints**: DynamoDB item size limit (400KB) is smaller than MongoDB's
effective cap (512KB configured / 16MB hard limit) — the DynamoDB backend
needs its own default `max_doc_bytes`/`max_field_bytes`, not the Mongo
defaults, or oversized-for-Dynamo-but-fine-for-Mongo events would be
needlessly truncated when the Mongo defaults were reused, or worse, rejected
by Dynamo if Mongo defaults were kept as-is (512KB > 400KB item cap).

**Scale/Scope**: Same single-process embedded scope as 001; DynamoDB writes
batch up to 25 items per `batch_write_item` call (a hard DynamoDB API limit),
vs Mongo's configurable `batch_size` (default 500) — the flush worker's
effective batch size must be capped per-backend.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

- **I. Library-First**: PASS — `DynamoSink` is a new, independently testable
  module (`sink/dynamo_sink.py`) behind the existing `SinkBackend` protocol;
  no changes to how the package is consumed.
- **II. CLI Interface**: N/A-by-design, same justification as 001 (embedded
  library, no CLI surface).
- **III. Test-First (NON-NEGOTIABLE)**: PASS — tests written before
  implementation for `DynamoSink`, backend selection in `Config`, and
  per-backend guardrail defaults.
- **IV. Integration Testing**: PASS — `DynamoSink` gets integration tests
  against `moto` by default (mirroring 001's `mongomock` approach for
  Mongo), satisfying "any code that talks to [the datastore] requires an
  integration test."
- **V. Simplicity & Observability**: PASS — reuses 001's buffer, worker,
  retry/backoff, and dead-letter machinery unchanged; the only new surface
  is the sink implementation and a config selector, not a parallel pipeline.

No violations requiring Complexity Tracking.

## Project Structure

### Documentation (this feature)

```text
specs/002-multi-backend-sinks/
├── plan.md              # This file
├── research.md          # Phase 0 output
├── data-model.md         # Phase 1 output
├── quickstart.md         # Phase 1 output
├── contracts/            # Phase 1 output (updated public API contract)
└── tasks.md              # Phase 2 output (/speckit-tasks, not created here)
```

### Source Code (repository root)

```text
src/nosqlsink/
├── config.py                  # MODIFIED: backend selector, per-backend guardrail defaults
├── sink/
│   ├── base.py                 # UNCHANGED: SinkBackend protocol already fits
│   ├── mongo_sink.py             # MODIFIED: ensure_indexes() tolerates unsupported options
│   └── dynamo_sink.py             # NEW: boto3-backed SinkBackend implementation
├── worker/
│   └── flush_worker.py             # MODIFIED: respect per-backend max batch size (Dynamo's 25-item cap)
└── (all other modules unchanged from 001)

tests/
├── unit/test_config_backend_selection.py   # NEW
├── integration/test_dynamo_sink.py          # NEW (moto-backed)
└── contract/test_api_dynamo_backend.py       # NEW (end-to-end via configure(backend="dynamodb"))
```

**Structure Decision**: Extends the existing single-project layout from
001 — no new top-level directories. New backend lives entirely under
`sink/dynamo_sink.py` plus the config/worker touch-points needed to make
batch size and size guardrails backend-aware.

## Complexity Tracking

*No constitution violations — table not needed.*
