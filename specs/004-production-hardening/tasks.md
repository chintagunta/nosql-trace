# Tasks: Production Hardening

**Input**: Design documents from `/specs/004-production-hardening/`
**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/api.md

**Tests**: INCLUDED — constitution Principle III (Test-First) is non-negotiable.
Every implementation task is preceded by a failing test task in the same story.

**Organization**: Grouped by user story from spec.md:
- **US1 (P1)**: Reliable multi-process service — Critical fixes FR-001..FR-006
- **US2 (P2)**: Non-blocking hot path — FR-011 write coalescing
- **US3 (P3)**: Operator capabilities — FR-007..FR-010, FR-012..FR-018

## Format: `[ID] [P?] [Story] Description`

---

## Phase 1: Setup

- [X] T001 Ship type marker: create empty `src/nosql_trace/py.typed`; verify wheel inclusion via `[tool.hatch.build.targets.wheel]` in `pyproject.toml` (FR-017)
- [X] T002 [P] Add module logger scaffold: `logging.getLogger("nosql_trace")` with `NullHandler` in `src/nosql_trace/__init__.py` (FR-010 foundation)

---

## Phase 2: Foundational (blocking)

**Purpose**: Metrics counters and error redaction are consumed by all three stories.

- [X] T003 Unit test for new metrics semantics (`retries`, `index_failures`, `queued` on push, `dropped` reserved for drops) in `tests/unit/test_metrics_semantics.py` (FR-018) — must fail
- [X] T004 Extend `Metrics` with `retries`/`index_failures` counters + `inc_retries`/`inc_index_failures`; include in `snapshot()` in `src/nosql_trace/_internal/metrics.py` (FR-018)
- [X] T005 [P] Unit test URI-userinfo redaction in `DeliveryError` message in `tests/unit/test_redaction.py::test_uri_redaction` (FR-014) — must fail
- [X] T006 [P] Redact `://user:pass@` → `://***@` in `DeliveryError.__init__` in `src/nosql_trace/errors.py` (FR-014, research R11)

---

## Phase 3: US1 — Reliable multi-process service (P1) 🎯 MVP

**Goal**: Zero deadlocks, safe signals, no cross-process buffer theft, fork safety, non-blocking flush.
**Independent test**: `uv run pytest tests/unit/test_buffer_deadlock_regression.py tests/integration/test_lifecycle_signals.py tests/integration/test_multiprocess_recovery.py tests/integration/test_flush_nonblocking.py --timeout=60`

### FR-001 deadlock

- [X] T007 [US1] Regression test: push 150 events through `SQLiteBuffer` with small `max_buffer_bytes`; assert completion under timeout in `tests/unit/test_buffer_deadlock_regression.py` — must hang/fail on current code
- [X] T008 [US1] Split `enforce_cap()` into `_enforce_cap_locked()` (raw SQL, assumes lock held); `push()` calls locked variant inside its critical section in `src/nosql_trace/buffer/sqlite_buffer.py` (research R1)

### FR-002 signals

- [X] T009 [P] [US1] Integration test in `tests/integration/test_lifecycle_signals.py`: subprocess configures library, receives SIGTERM, exits within timeout; separate case asserts a pre-installed user handler still runs (POSIX; skip on Windows) — must fail
- [X] T010 [US1] Rework `src/nosql_trace/worker/lifecycle.py`: save `signal.getsignal()`, chain callable prior handlers, re-raise via `SIG_DFL` + `os.kill` for default disposition, main-thread-only install, atexit fallback (research R2)

### FR-003 recovery liveness

- [X] T011 [P] [US1] Integration test in `tests/integration/test_multiprocess_recovery.py`: (a) live sibling pid file untouched, (b) dead pid file's `pending_logs` AND `dead_letter` rows recovered, (c) unparseable-pid file only claimed when mtime >1h — must fail
- [X] T012 [US1] Add `_pid_alive(pid)` (POSIX `os.kill(pid,0)`, Windows `ctypes` OpenProcess) and gate `_recover_stale_files()`; copy `dead_letter` rows too in `src/nosql_trace/buffer/sqlite_buffer.py` (research R3)

### FR-004 fork guard

- [X] T013 [P] [US1] Fork test in `tests/integration/test_multiprocess_recovery.py::test_fork_reinit`: `os.fork()` child logs events → lands in child-pid buffer file, parent state untouched (POSIX-only) — must fail
- [X] T014 [US1] Store `pid` on `_Runtime` at `configure()`; `_build_and_push_event()` compares `os.getpid()` and re-runs wiring from stored `Config` on mismatch in `src/nosql_trace/config.py` + `src/nosql_trace/api.py` (research R4)

### FR-005/FR-006 non-blocking flush + wake

- [X] T015 [P] [US1] Integration test in `tests/integration/test_flush_nonblocking.py`: failing sink + `flush(timeout=2)` returns ≤ timeout with no backoff sleep in caller thread; second case: push `batch_size` events wakes worker before `flush_interval_s` elapses — must fail
- [X] T016 [US1] Rework `FlushWorker`: `_flush_requested`/`_flush_done` events, `flush_now()` signals + waits (never executes batches), backoff via `_stop_requested.wait(backoff)`, single-consumer invariant in `src/nosql_trace/worker/flush_worker.py` (research R5)
- [X] T017 [US1] Wire size-threshold wake: `push()` calls `worker.notify_size_threshold()` when pending ≥ `batch_size` in `src/nosql_trace/buffer/sqlite_buffer.py` + `src/nosql_trace/config.py` (FR-006)
- [X] T018 [US1] Update `api.flush()` to delegate to the new wait-based `flush_now(timeout)` in `src/nosql_trace/api.py`

**Checkpoint**: US1 suite green + full existing suite green ⇒ shippable MVP.

---

## Phase 4: US2 — Non-blocking hot path (P2)

**Goal**: `log_event()` memory-only (p99 <100µs); batched SQLite commits.
**Independent test**: `uv run pytest tests/integration/test_coalesced_commits.py` + benchmark p99 <100µs.

- [X] T019 [US2] Test in `tests/integration/test_coalesced_commits.py`: with `durable_push=False`, `push()` performs no SQLite commit on caller thread (patch `sqlite3`/count txns); events durable after `commit_interval_s`; `size()` includes staged deque; `durable_push=True` restores per-event commit; `flush()`/`stop()` drain staged first — must fail
- [X] T020 [US2] Add `commit_batch_size`/`commit_interval_s`/`durable_push` Config fields + validation in `src/nosql_trace/config.py` (data-model.md)
- [X] T021 [US2] Implement staging deque in `SQLiteBuffer`: `push()` appends (memory-only unless `durable_push`); new `drain_staged()` commits one batched txn; `size()`/`oldest_pending_age_s()` account for staged rows in `src/nosql_trace/buffer/sqlite_buffer.py` (research R6)
- [X] T022 [US2] Worker drains staged deque at top of each loop iteration and on wake/flush/stop in `src/nosql_trace/worker/flush_worker.py`
- [X] T023 [US2] Extend `benchmarks/` with coalesced-push benchmark asserting p99 <100µs at 5k events/s

**Checkpoint**: asyncio scenario satisfied without async API.

---

## Phase 5: US3 — Operator capabilities (P3)

**Goal**: Accurate health, correct truncation, Dynamo TTL, logging, sampling, redaction hook, OTel bridge, read API.
**Independent test**: `uv run pytest tests/unit/test_truncation_bytes.py tests/unit/test_sampling.py tests/unit/test_redaction.py tests/unit/test_otel_bridge.py tests/integration/test_dynamo_ttl.py tests/integration/test_read_api.py tests/contract/test_api_hardening.py`

### FR-007 health accuracy

- [X] T024 [P] [US3] Contract test in `tests/contract/test_api_hardening.py`: `trace_health()["buffer_size_bytes"]` == buffer file size; `retries` increments on requeue, independent of `failed` — must fail
- [X] T025 [US3] Add `file_size_bytes()` to `SQLiteBuffer` + `BufferBackend` protocol in `src/nosql_trace/buffer/`; `trace_health()` uses it and real `retries` counter (worker calls `inc_retries` in `_handle_transient_failure`) in `src/nosql_trace/api.py` + `src/nosql_trace/worker/flush_worker.py`

### FR-008 byte truncation

- [X] T026 [P] [US3] Unit test in `tests/unit/test_truncation_bytes.py`: multibyte payload never exceeds `max_field_bytes` post-truncation, no mid-codepoint slice (decodes cleanly) — must fail
- [X] T027 [US3] Truncate via `raw.encode()[:n].decode("utf-8", errors="ignore")` in `src/nosql_trace/serialization.py` (research R7)

### FR-009 Dynamo TTL

- [X] T028 [P] [US3] Moto test in `tests/integration/test_dynamo_ttl.py`: `ttl_seconds` set ⇒ items carry `expires_at` ≈ now+ttl; `ensure_indexes()` calls `update_time_to_live`, tolerates already-enabled — must fail
- [X] T029 [US3] Add `expires_at` in `_to_dynamo_item()` + TTL enablement in `ensure_indexes()` (log-not-fatal on failure, `inc_index_failures`) in `src/nosql_trace/sink/dynamo_sink.py` (research R8)

### FR-010 logging

- [X] T030 [US3] Add WARNING logs on delivery failure/dead-letter/drop, INFO on configure/shutdown, DEBUG on flush batches; assert no payload contents logged, in `src/nosql_trace/worker/flush_worker.py`, `src/nosql_trace/buffer/sqlite_buffer.py`, `src/nosql_trace/config.py` + caplog test in `tests/unit/test_metrics_semantics.py::test_logging_no_payload` (research R9)

### FR-012 sampling

- [X] T031 [P] [US3] Unit test in `tests/unit/test_sampling.py`: deterministic per-trace keep/drop from trace_id, all-or-nothing per trace, `sample_rate` validation raises outside [0,1] — must fail
- [X] T032 [US3] Add `sample_rate` Config field + deterministic trace_id-hash gate in `_build_and_push_event()` in `src/nosql_trace/config.py` + `src/nosql_trace/api.py` (research R10)

### FR-013 redaction hook

- [X] T033 [P] [US3] Unit test in `tests/unit/test_redaction.py::test_redact_callback`: callback mutates event pre-buffer; returning None drops event — must fail
- [X] T034 [US3] Add `redact_callback` Config field, applied before `sanitize_event()` in `src/nosql_trace/config.py` + `src/nosql_trace/api.py`

### FR-015 OTel bridge

- [X] T035 [P] [US3] Unit test in `tests/unit/test_otel_bridge.py` with fake `opentelemetry` module in `sys.modules`: active span ⇒ trace_id/parent_span_id defaults; absent package ⇒ no-op — must fail
- [X] T036 [US3] Create `src/nosql_trace/_internal/otel.py` soft-import bridge; wire defaults into `_build_and_push_event()` in `src/nosql_trace/api.py` (research R12)

### FR-016 read API

- [X] T037 [P] [US3] Integration test in `tests/integration/test_read_api.py`: mongomock `get_trace()` returns ts-ascending events; `list_traces(tenant_id=...)` filters; moto Dynamo path queries GSI; unconfigured ⇒ `[]` — must fail
- [X] T038 [US3] Add optional `read_trace()`/`list_traces()` to `src/nosql_trace/sink/base.py`, implement in `src/nosql_trace/sink/mongo_sink.py` (indexed queries) and `src/nosql_trace/sink/dynamo_sink.py` (GSI query, scan fallback + WARNING) (research R13)
- [X] T039 [US3] Expose module-level `get_trace()`/`list_traces()` in `src/nosql_trace/api.py` + export in `src/nosql_trace/__init__.py` (contracts/api.md)

---

## Phase 6: Polish

- [X] T040 [P] Run full suite + benchmarks: `uv run pytest` and `benchmarks/` p99 check; fix regressions
- [X] T041 [P] Update `README.md`: new Config fields, sampling/redaction/read API, `durable_push` crash-window release note (contracts/api.md Compatibility)
- [X] T042 Execute quickstart.md validation scenarios end-to-end; record outcomes in `specs/004-production-hardening/quickstart.md`

---

## Dependencies

- Phase 2 → all stories (metrics/redaction consumed everywhere)
- US1 → US2 (T016 single-consumer invariant is the base for T022 drain hooks)
- US3 independent of US2 except T025 (`size()` semantics — run after T021 if both in flight)
- Within each FR: test task strictly before its implementation task

## Parallel Examples

- US1: T009, T011, T013, T015 (test authoring, distinct files) in parallel; then T008/T010/T012/T014 in parallel (distinct modules), T016–T018 sequential
- US3: all [P] test tasks (T024/T026/T028/T031/T033/T035/T037) in parallel; impl pairs mostly independent — T027, T029, T036 parallel; T025/T032/T034/T039 all touch `api.py` — sequential

## Implementation Strategy

**MVP = Phase 1 + 2 + US1** — removes every ship-blocker; library production-safe even without US2/US3. Then US2 (perf/asyncio), then US3 capabilities in any FR order. Each checkpoint leaves the suite green and the package releasable.
