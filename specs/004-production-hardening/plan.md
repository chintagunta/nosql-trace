# Implementation Plan: Production Hardening

**Branch**: `004-production-hardening` | **Date**: 2026-07-24 | **Spec**: [spec.md](./spec.md)

**Input**: Five-axis code review findings (2026-07-24): 5 Critical bugs,
6 Required fixes, 7 missing production capabilities.

## Summary

Fix the ship-blocking concurrency/lifecycle bugs (push deadlock, signal
hijack, multi-process buffer theft, fork unsafety, caller-thread backoff
sleeps), correct the health/truncation/TTL/metrics defects, and add the
production capabilities the library's positioning implies: structured
logging, write coalescing (which also makes the hot path asyncio-safe),
per-trace sampling, PII redaction hook, credential redaction, OTel context
bridging, a minimal read API, and `py.typed`. Everything reuses the
existing buffer→worker→sink pipeline; no new threads, no new required
dependencies, no public API breaks.

## Technical Context

**Language/Version**: Python 3.12 (unchanged).

**Primary Dependencies**: None added. `opentelemetry-api` used via soft
import only (FR-015). Windows pid-liveness via `ctypes` (stdlib).

**Storage**: SQLite buffer schema unchanged. New in-memory staging deque in
front of it (FR-011). Dynamo items gain `expires_at` attribute (FR-009).

**Testing**: `pytest` + mongomock + moto (existing conventions). New
regression tests for each Critical fix, including a
`multiprocessing`-based fork/liveness test (POSIX-only, skipped on
Windows) and a deterministic 100+-push deadlock regression.

**Target Platform / Project Type**: Unchanged; single embedded library.

**Performance Goals**: `log_event()` p99 < 100µs (memory-only push path);
worker sustains ≥5k events/s to SQLite in batched txns (existing
`benchmarks/` extended to cover coalesced path).

**Constraints**: `durable_push=False` default trades a bounded crash window
(≤`commit_batch_size` staged events) for the non-blocking hot path —
explicit config escape hatch and release note required. Signal chaining
only installable from the main thread. Dynamo GSI/TTL setup remains
asynchronous server-side (documented, unchanged from 003).

**Scale/Scope**: ~10 modified files, 0 new source modules except
`py.typed`; all research decisions resolved in [research.md](./research.md)
— no NEEDS CLARIFICATION outstanding.

## Constitution Check

- **I. Library-First**: PASS — all changes are to existing self-contained
  modules; read API lives on the sink protocol, not a side script.
- **II. CLI Interface**: N/A-by-design (same justification as 001–003:
  embedded library, no new I/O boundary).
- **III. Test-First (NON-NEGOTIABLE)**: PASS — every FR maps to a failing
  regression/behavior test written first (deadlock, signal chaining,
  liveness gate, fork guard, caller-thread non-blocking, byte truncation,
  TTL attribute, sampling determinism, redaction, read API).
- **IV. Integration Testing**: PASS — Mongo read API + credential
  redaction and Dynamo `expires_at`/GSI-query paths get
  mongomock/moto-backed integration tests extending existing suites.
- **V. Simplicity & Observability**: PASS — no new threads or deps; the
  coalescing deque is the one new moving part and it directly serves two
  requirements (FR-011 hot-path latency + asyncio scenario). Structured
  logging (FR-010) is itself a constitution-V requirement being paid down.

No violations; Complexity Tracking not needed.

## Project Structure

### Documentation (this feature)

```text
specs/004-production-hardening/
├── plan.md          # This file
├── spec.md          # Feature spec (from review findings)
├── research.md      # Phase 0 — 13 resolved decisions
├── data-model.md    # Phase 1 — config/runtime/metrics/state changes
├── contracts/api.md # Phase 1 — public API contract deltas
├── quickstart.md    # Phase 1 — validation guide
└── tasks.md         # Phase 2 (/speckit-tasks, not created here)
```

### Source Code (repository root)

```text
src/nosql_trace/
├── py.typed                    # NEW (FR-017)
├── config.py                   # MODIFIED: sample_rate/redact_callback/
│                                 commit_*/durable_push; _Runtime.pid;
│                                 fork guard hook (FR-004, FR-011..013)
├── api.py                      # MODIFIED: fork-guard check, sampling gate,
│                                 redact hook, OTel defaults, flush() waits
│                                 on worker, get_trace()/list_traces(),
│                                 trace_health() real bytes/retries
│                                 (FR-004/005/007/012/013/015/016)
├── serialization.py            # MODIFIED: byte-safe truncation (FR-008)
├── errors.py                   # MODIFIED: URI userinfo redaction in
│                                 DeliveryError (FR-014)
├── _internal/
│   ├── metrics.py              # MODIFIED: retries/index_failures; queued
│   │                             wired (FR-018)
│   └── otel.py                 # NEW: soft-import OTel context bridge (FR-015)
├── buffer/
│   ├── base.py                 # MODIFIED: protocol additions (staging drain,
│   │                             file_size_bytes)
│   └── sqlite_buffer.py        # MODIFIED: _enforce_cap_locked (FR-001),
│                                 pid-liveness recovery + dead_letter
│                                 recovery (FR-003), staging deque +
│                                 batched commits (FR-011)
├── sink/
│   ├── base.py                 # MODIFIED: optional read_trace/list_traces
│   ├── mongo_sink.py           # MODIFIED: read API (FR-016), redacted errors
│   └── dynamo_sink.py          # MODIFIED: expires_at + update_time_to_live
│                                 (FR-009), GSI-backed read API (FR-016)
└── worker/
    ├── flush_worker.py         # MODIFIED: request/done flush events,
    │                             single-consumer, wait-based backoff,
    │                             deque drain, size-threshold wake
    │                             (FR-005/006/011)
    └── lifecycle.py            # MODIFIED: handler chaining, main-thread
                                  guard, SIG_DFL re-raise (FR-002)

tests/
├── unit/
│   ├── test_buffer_deadlock_regression.py   # NEW (FR-001)
│   ├── test_truncation_bytes.py             # NEW (FR-008)
│   ├── test_sampling.py                     # NEW (FR-012)
│   ├── test_redaction.py                    # NEW (FR-013, FR-014)
│   ├── test_otel_bridge.py                  # NEW (FR-015, fake otel module)
│   └── test_metrics_semantics.py            # NEW (FR-018)
├── integration/
│   ├── test_lifecycle_signals.py            # NEW (FR-002)
│   ├── test_multiprocess_recovery.py        # NEW (FR-003, FR-004; POSIX)
│   ├── test_flush_nonblocking.py            # NEW (FR-005, FR-006)
│   ├── test_coalesced_commits.py            # NEW (FR-011)
│   ├── test_dynamo_ttl.py                   # NEW (FR-009, moto)
│   └── test_read_api.py                     # NEW (FR-016, mongomock+moto)
└── contract/
    └── test_api_hardening.py                # NEW (FR-007, health keys;
                                               get_trace/list_traces contract)

pyproject.toml                  # MODIFIED: ship py.typed in wheel
```

**Structure Decision**: Pure modification of the 001–003 layout; only new
source files are the `py.typed` marker and `_internal/otel.py` (isolated so
the soft import never touches the base import graph).

## Implementation Order (informs /speckit-tasks)

1. Critical fixes FR-001..FR-005 (independent, each test-first).
2. FR-011 coalescing + FR-006 wake (worker/buffer rework builds on FR-005's
   single-consumer invariant).
3. FR-007/008/009/010/018 (small, independent).
4. FR-012..FR-017 (capabilities; independent of each other).

## Complexity Tracking

*No constitution violations — table not needed.*
