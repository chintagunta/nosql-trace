# Phase 0 Research: Production Essentials

## Note (Polish phase, T048): benchmark rerun

`benchmarks/bench_latency.py` fails on this Windows dev machine with a
`PermissionError` during `tempfile.TemporaryDirectory` cleanup (a SQLite
file handle still open when `shutil.rmtree` runs). Confirmed via `git
stash` that this reproduces identically against `main` before this
feature's changes — pre-existing, unrelated to identity-field/`llm_usage`
handling. No hot-path regression from this feature; the benchmark's
Windows cleanup issue is a separate, pre-existing bug.

## Decision: Identity fields propagate via a new `trace()` context manager, not new `log_event()` kwargs alone

- **Decision**: Add `session_id`/`user_id`/`tenant_id`/`workflow_id` as
  contextvars (mirroring the existing `trace_id` contextvar in
  `context.py`), and introduce a new top-level `trace()` context manager in
  `api.py` that sets all of them (plus `trace_id`) for the duration of the
  `with` block. `log_event()` and `span()` read the identity contextvars the
  same way `log_event()` already reads `context.get_trace_id()` today,
  falling back to explicit kwargs if the caller passes them directly.
- **Rationale**: The spec's proposed shape (`with trace(session_id=...,
  user_id=..., tenant_id=..., workflow_id=...):`) matches how `trace_id` is
  already threaded implicitly through nested `span()` calls via
  `contextvars` — reusing that exact mechanism for the three new identity
  fields is the smallest change that fits the existing propagation model,
  and requires no changes to callers who already nest `span()`/`log_event()`
  calls inside a trace.
- **Alternatives considered**: Passing identity fields as explicit kwargs on
  every `log_event()`/`span()` call (rejected — reintroduces exactly the
  manual-plumbing problem the roadmap calls out); storing identity fields
  only in `metadata` (rejected — spec FR-002 explicitly requires top-level,
  backend-native queryable fields).

## Decision: MongoDB indexing via a new compound index; DynamoDB indexing via `update_table` GSI creation, tolerant of async propagation

- **Decision**: `MongoSink.ensure_indexes()` gains one more entry in its
  existing tolerant `index_specs` list: a compound index on
  `(tenant_id, session_id, ts)`. `DynamoSink.ensure_indexes()` calls
  `update_table` to add a Global Secondary Index (partition key
  `tenant_id`, sort key `session_id`) if it doesn't already exist, catching
  and ignoring `ResourceInUseException` (GSI already being created/exists)
  the same way Mongo's `ensure_indexes()` already tolerates unsupported
  index options.
- **Rationale**: DynamoDB has no on-demand secondary-index creation
  equivalent of MongoDB's `create_index()` for an existing table's *data
  path* — but `update_table` can add a GSI to an existing table after the
  fact; it's just asynchronous (the index enters `CREATING` status and
  isn't immediately queryable). This is the closest DynamoDB analogue to
  the existing Mongo `ensure_indexes()` pattern, and reuses the exact
  "attempt, tolerate a specific expected failure, never hard-fail
  `configure()`" shape already established for Mongo-flavor compatibility in
  002.
- **Alternatives considered**: Requiring the user to pre-create the GSI
  out-of-band before calling `configure()` (rejected — inconsistent with
  Mongo's do-it-for-me `ensure_indexes()` and against the "safe by default"
  principle from 002); using DynamoDB's `Query` with no GSI and relying on
  a table scan with a filter expression (rejected — defeats FR-003's
  explicit "avoid full scans" requirement).

## Decision: `LLMUsage` is a nested dataclass, exempted from truncation by name, not by a generic "protected fields" mechanism

- **Decision**: Add a new `LLMUsage` dataclass (`model`, `provider`,
  `prompt_tokens`, `completion_tokens`, `total_tokens`, `latency`, `cost`)
  and a `llm_usage: LLMUsage | None` field on `LogEvent`. `sanitize_event()`
  in `serialization.py` is changed to only ever inspect/truncate `input`
  and `output` (as today) — `llm_usage` is never touched by the size
  guardrail because the guardrail's per-field loop is hardcoded to
  `("input", "output")`. `dumps_event`/`loads_event` gain the same kind of
  special-case reconstruction already used for `kind`/`ts`, so `llm_usage`
  round-trips through the SQLite buffer as an `LLMUsage` instance rather
  than a bare dict.
- **Rationale**: The existing guardrail only ever truncates `input`/
  `output` by explicit field name already (not "every large field") — so
  "protecting" `llm_usage` requires no new flag or exemption list, only
  *not adding it* to that fixed tuple. This is the simplest possible
  implementation of FR-005, with zero risk of a future field accidentally
  being added to the truncation loop and silently starting to truncate
  cost data.
- **Alternatives considered**: A generic `protected_fields: set[str]`
  mechanism on `sanitize_event` (rejected — no second protected field
  exists yet to justify the abstraction; YAGNI per constitution
  Principle V).

## Decision: `log_llm()` is a thin wrapper over `log_event()`, not a parallel code path

- **Decision**: `log_llm()` in `api.py` builds an `LLMUsage` from its
  keyword arguments, constructs a `LogEvent` with `kind=EventKind.LLM_CALL`
  and `llm_usage` set, and otherwise reuses `log_event()`'s existing
  sanitize → buffer-push → fail-silently flow verbatim (extracted as a
  shared internal helper rather than duplicated).
- **Rationale**: `log_llm()` is a convenience shape over the exact same
  event pipeline `log_event()` already uses; a second parallel
  serialize/buffer/deliver path would be the kind of "second use case"
  duplication Principle V explicitly warns against, and would double the
  surface area needing tests.
- **Alternatives considered**: A dedicated `log_llm()` pipeline bypassing
  `log_event()` for perceived performance (rejected — no measured need,
  and `log_event()`'s hot path is already sub-millisecond per the existing
  performance goals; premature optimization).

## Decision: `trace_health()`/`replay()`/`replay_errors()`/`export_dead_letters()` wrap existing buffer/metrics state, no new storage

- **Decision**: Add three new methods to `SQLiteBuffer` (and the
  `BufferBackend` protocol): `dead_letter_snapshot()` (read dead-letter rows
  without deleting), `requeue_dead_letters(ids=None, *, only_errors=False)`
  (moves matching dead-letter rows back into `pending_logs` with
  `attempts` reset to 0, `INSERT OR IGNORE` on `id` for dedup), and
  `oldest_pending_age_s()` (age of the oldest row in `pending_logs`).
  `trace_health()` in `api.py` combines `Metrics.snapshot()` (already
  exists) with `buffer.size()`, `buffer.oldest_pending_age_s()`, and a new
  dead-letter count. `replay()` calls `requeue_dead_letters()` then
  `runtime.worker.flush_now()` (already exists, used by `flush()` today) to
  force immediate redelivery. `replay_errors()` passes `only_errors=True`.
  `export_dead_letters()` calls `dead_letter_snapshot()` directly with no
  mutation.
- **Rationale**: The dead-letter table, retry counters, and
  dedup-by-event-id (via each sink's idempotent-overwrite write path,
  already established in 002's research.md) all already exist; this is
  purely a thin public-API wrapper per the roadmap's own framing ("cheapest
  win... just needs a public-facing wrapper"). Reusing `flush_now()` for
  redelivery means `replay()` gets the exact same retry/backoff/circuit
  breaker/dead-letter-again behavior as normal flushing, for free.
- **Alternatives considered**: A separate redelivery code path in
  `replay()` that calls `sink.write()` directly (rejected — would
  duplicate `FlushWorker`'s error classification and backoff logic instead
  of reusing it); persisting a separate "error classification" taxonomy for
  `replay_errors()` (rejected — `DeliveryError.transient` combined with
  "in dead_letter table at all" already answers "is this an error", no new
  taxonomy needed per spec Assumptions).

## Decision: SDK auto-instrumentation ships as a new `integrations/` subpackage with per-SDK optional extras, never imported by `nosql_trace/__init__.py`

- **Decision**: Add `src/nosql_trace/integrations/{openai,anthropic,
  langchain,crewai,agno,llamaindex,pydanticai}.py`, each exposing one
  `trace_<sdk>()` decorator/wrapper factory. None of these modules are
  imported from `nosql_trace/__init__.py` — a user imports
  `from nosql_trace.integrations.openai import trace_openai` directly.
  `pyproject.toml` gains one `[project.optional-dependencies]` extra per
  SDK (e.g. `openai = ["openai>=1.0"]`). Each integration module imports
  its target SDK at module import time and raises a `ConfigurationError`
  naming the missing extra (`pip install nosql_trace[openai]`) if that
  import fails.
- **Rationale**: This is the only way to satisfy FR-012 (base install adds
  zero new runtime deps) while still satisfying FR-013 (clear error
  naming the missing extra) — if the integration modules were imported
  eagerly from the package `__init__.py`, installing the base library
  would require all seven SDKs to be importable, defeating the entire
  point of optional extras.
- **Alternatives considered**: A single `integrations` extra bundling all
  seven SDKs (rejected — forces installing SDKs a user doesn't use,
  contradicting the roadmap's explicit reasoning for scoping this
  per-SDK); lazy dynamic `importlib` dispatch keyed by string name instead
  of one module per SDK (rejected — adds indirection for no benefit; a
  plain module per SDK is simpler to read, test, and document).

## Decision: Each `trace_<sdk>()` wraps the SDK's client/completion call by patching or subclassing at the narrowest point, using `log_llm()` under the hood

- **Decision**: Each integration wraps the single call site closest to the
  actual API request (e.g. `openai`'s `chat.completions.create`,
  `anthropic`'s `messages.create`) rather than instrumenting every method
  the SDK exposes, and records the call via `log_llm()` (model, provider,
  token usage, latency pulled from the SDK response object where
  available) wrapped in the existing `span()` context manager so
  parent/child span relationships compose correctly with surrounding
  manual `span()`/`traced()` usage.
- **Rationale**: Matches spec Assumption ("scoped to the minimum viable
  integration point... not a comprehensive instrumentation of every
  method") and directly reuses `log_llm()` and `span()` instead of
  building a third event-recording path.
- **Alternatives considered**: Full method-level instrumentation of each
  SDK's entire surface (rejected — explicitly out of scope per spec
  Assumptions, and a much larger, harder-to-maintain surface for
  uncertain benefit).
