# Feature Specification: Production Essentials (Identity, Cost Tracking, Health/Replay, SDK Auto-Instrumentation)

**Feature Branch**: `003-production-essentials`

**Created**: 2026-07-22

**Status**: Draft

**Input**: User description: "Production readiness essentials (P0/P0.5 from upgrade roadmap): (1) first-class session_id/user_id/tenant_id/workflow_id identity fields on LogEvent with per-backend indexing (Mongo compound index, Dynamo GSI); (2) token & cost tracking via a log_llm() helper and a protected LLMUsage sub-schema (model/provider/prompt_tokens/completion_tokens/total_tokens/latency/cost) that is exempt from size-guardrail truncation; (3) public trace_health() API plus replay()/replay_errors()/export_dead_letters() wrapping the already-existing internal dead-letter and metrics machinery, reusing the existing dedup-by-event-id path for safe replay; (4) opt-in SDK auto-instrumentation decorators (@trace_openai(), @trace_anthropic(), @trace_langchain(), @trace_crewai(), @trace_agno(), @trace_llamaindex(), @trace_pydanticai()) shipped as optional extras so the no-extra-runtime-deps guarantee holds for users who don't install them. Source roadmap: upgrade.md (sections 1, 2, 3, 3.5). Explicitly out of scope: configure_from_env(), sampling, multi-sink fan-out, OpenTelemetry/OTLP, async support, trace viewer, search/query API."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Identity-Scoped Tracing (Priority: P1)

A team running a multi-tenant agentic system wants every event tagged with `tenant_id`, `user_id`, `session_id`, and `workflow_id` so they can group and filter traces by customer, user, session, or workflow without grepping raw JSON metadata.

**Why this priority**: Without identity fields, production debugging collapses into unstructured blob-scanning. This is the foundational data model change every other story in this feature (and future roadmap items like sampling-by-tenant) builds on.

**Independent Test**: Start a trace with `session_id`, `user_id`, `tenant_id`, and `workflow_id` set; flush; confirm the delivered record has these as first-class, independently queryable fields (not nested inside `metadata`), and that a backend-native query (Mongo compound index query / Dynamo GSI query) returns it without a full collection/table scan.

**Acceptance Scenarios**:

1. **Given** a `trace()` call with `session_id`, `user_id`, `tenant_id`, and `workflow_id` supplied, **When** the trace's events are flushed to the configured backend, **Then** each stored record carries these four fields at the top level of the schema.
2. **Given** a `trace()` call that omits identity fields, **When** the trace's events are flushed, **Then** the stored records omit or null those fields without error (all four fields are optional).
3. **Given** identity fields are populated for many events across a backend, **When** a caller queries by `tenant_id` + `session_id`, **Then** the backend answers the query using an index (Mongo compound index / Dynamo GSI) rather than a full scan.

---

### User Story 2 - LLM Token & Cost Tracking (Priority: P1)

A team wants to log every LLM call's token counts, latency, and cost through one helper (`log_llm()`) instead of hand-rolling `metadata` conventions, and wants those fields guaranteed to survive the library's existing size-guardrail truncation even when the surrounding payload is large.

**Why this priority**: Cost is the first thing production teams check, ahead of latency or error rate. Without a standard shape, every team invents its own inconsistent convention, and today's truncation logic could silently drop cost data under byte-cap pressure.

**Independent Test**: Call `log_llm()` with model/provider/token/latency/cost fields and an oversized `input`/`output` payload that triggers existing truncation; confirm the delivered record still contains the full, untruncated usage sub-schema while `input`/`output` are truncated as today.

**Acceptance Scenarios**:

1. **Given** a call to `log_llm(model=..., provider=..., prompt_tokens=..., completion_tokens=..., total_tokens=..., latency=..., cost=..., input=..., output=...)`, **When** the event is flushed, **Then** the stored record contains a structured usage sub-schema with all supplied fields.
2. **Given** an `input`/`output` payload large enough to trigger the existing per-field/per-document size guardrail, **When** the event is flushed, **Then** `input`/`output` are truncated per existing behavior, but the token/cost/latency/model/provider fields are never truncated or dropped.
3. **Given** `log_llm()` is called with only the required subset of fields (e.g., no `cost` because the caller doesn't track pricing), **When** the event is flushed, **Then** the stored record omits the missing optional fields without error.

---

### User Story 3 - Operational Health & Dead-Letter Replay (Priority: P2)

An on-call engineer wants to check buffer/delivery health (`trace_health()`) and replay or export dead-lettered events (`replay()`, `replay_errors()`, `export_dead_letters()`) without reading internal source code, using the counters and dead-letter storage that already exist internally.

**Why this priority**: The underlying mechanism (dead-letter table, internal metrics counters) already exists — this is the cheapest win in the roadmap, but it's still P2 relative to the schema changes above because it's an operability nicety, not something that changes what gets recorded.

**Independent Test**: Force a delivery failure so an event lands in the dead-letter table; call `trace_health()` and confirm it reports the failed/pending counts; call `replay()` and confirm the event is redelivered exactly once (using the existing dedup-by-event-id path); call `export_dead_letters()` and confirm it returns the remaining dead-lettered records for inspection.

**Acceptance Scenarios**:

1. **Given** the buffer has pending, failed, and successfully-flushed events, **When** `trace_health()` is called, **Then** it returns counts for pending, failed, and retried events, current buffer size, and the age of the oldest unflushed event.
2. **Given** one or more events sit in the dead-letter store, **When** `replay()` is called, **Then** all dead-lettered events are re-attempted for delivery, and events that succeed are removed from the dead-letter store exactly once (no duplicate delivery, reusing the existing dedup-by-event-id mechanism).
3. **Given** dead-lettered events include both a validation error and a delivery error, **When** `replay_errors()` is called, **Then** only the error-classified subset is replayed (behavior for how classifications are distinguished is defined by existing internal error classification).
4. **Given** dead-lettered events exist, **When** `export_dead_letters()` is called, **Then** it returns the dead-lettered records (including error reason) without removing them from the dead-letter store, for offline inspection.

---

### User Story 4 - Zero-Code-Change SDK Instrumentation (Priority: P3)

A developer using OpenAI, Anthropic, LangChain, CrewAI, Agno, LlamaIndex, or PydanticAI wants to add tracing by applying a decorator (e.g., `@trace_openai()`) instead of sprinkling manual `log_event()` calls through their code, and wants this to add zero runtime dependencies unless they opt into the specific SDK integration they use.

**Why this priority**: This is the largest, most SDK-surface-dependent piece of the bundle (seven separate integrations) and depends on the identity and LLM-usage schemas from Stories 1 and 2 being in place first, so it is sequenced last within this feature.

**Independent Test**: Install the library with the `[openai]` extra only; apply `@trace_openai()` to a client; make a chat completion call; confirm a trace event is recorded automatically with no manual `log_event()`/`log_llm()` call in the calling code, and confirm importing the base library without any extras installed does not fail or require any of the seven SDKs.

**Acceptance Scenarios**:

1. **Given** the base library is installed with no optional extras, **When** it is imported, **Then** import succeeds with no dependency on any of the seven supported SDKs.
2. **Given** a user installs the `[openai]` extra and applies `@trace_openai()` to their client or call site, **When** a chat completion call is made, **Then** a trace event is automatically recorded with model, provider, token usage, and latency populated, without an explicit `log_event()`/`log_llm()` call.
3. **Given** a user applies `@trace_anthropic()`, `@trace_langchain()`, `@trace_crewai()`, `@trace_agno()`, `@trace_llamaindex()`, or `@trace_pydanticai()` (each requiring only its own extra), **When** the corresponding SDK/framework call is made, **Then** it is automatically traced the same way, independent of whether any other decorator's extra is installed.
4. **Given** a decorator's corresponding extra is NOT installed, **When** the user attempts to apply that specific decorator, **Then** the library raises a clear, actionable error identifying the missing extra rather than an opaque `ImportError`.

### Edge Cases

- What happens when identity fields (`session_id`, etc.) contain values exceeding a backend's key/index size limits? System MUST apply the same truncation/validation guardrails used for existing fields rather than rejecting the whole event outright.
- How does the system handle `replay()` being called concurrently with new events still failing and landing in the dead-letter store? Replay MUST operate on a snapshot of dead-lettered events at call time, not race indefinitely with new failures.
- What happens when `log_llm()` is called with a negative or nonsensical token/cost value? System MUST accept the value as provided (no business-logic validation of token/cost correctness) — this library records what it's given, it does not audit LLM provider billing.
- What happens when an auto-instrumentation decorator wraps a call that itself raises an exception (e.g., the LLM API call fails)? The failure MUST still be recorded as a traced event (with error information), and the original exception MUST propagate to the caller unchanged.
- What happens when two different auto-instrumentation decorators wrap the same call site (e.g., `@trace_openai()` used inside a `@trace_langchain()`-traced step)? Both MUST be able to record their respective spans without duplicate top-level events or corrupting the trace/span parent-child relationship.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST support optional `session_id`, `user_id`, `tenant_id`, and `workflow_id` fields as first-class attributes of a trace/event, settable via the existing `trace()` context manager and propagated to every event recorded within that trace.
- **FR-002**: System MUST persist identity fields as top-level, backend-native queryable fields (not nested inside the free-form `metadata` dict) for every configured backend.
- **FR-003**: System MUST index identity fields at the sink level per backend (a compound index for MongoDB; a Global Secondary Index for DynamoDB) so identity-based lookups avoid full scans.
- **FR-004**: System MUST provide a `log_llm()` helper accepting `model`, `provider`, `prompt_tokens`, `completion_tokens`, `total_tokens`, `latency`, `cost`, `input`, and `output`, all optional except a minimal identifying subset (`model`, `provider`).
- **FR-005**: System MUST store LLM usage data (`model`, `provider`, tokens, `cost`, `latency`) as a structured, protected sub-schema that existing size-guardrail truncation logic MUST NOT truncate or drop, regardless of overall event size.
- **FR-006**: System MUST continue to apply existing truncation behavior to `input`/`output` fields passed to `log_llm()`, unchanged from current `log_event()` behavior.
- **FR-007**: System MUST expose a public `trace_health()` function returning at minimum: pending event count, failed event count, retry count, current buffer size, and age of the oldest unflushed event.
- **FR-008**: System MUST expose a public `replay()` function that re-attempts delivery of all dead-lettered events, using the existing dedup-by-event-id mechanism to prevent duplicate delivery of events that succeed.
- **FR-009**: System MUST expose a public `replay_errors()` function that replays only the subset of dead-lettered events classified as errors (using the library's existing internal error classification), leaving other dead-lettered events untouched.
- **FR-010**: System MUST expose a public `export_dead_letters()` function that returns dead-lettered records (including failure reason) for inspection without removing them from the dead-letter store.
- **FR-011**: System MUST provide auto-instrumentation decorators — `@trace_openai()`, `@trace_anthropic()`, `@trace_langchain()`, `@trace_crewai()`, `@trace_agno()`, `@trace_llamaindex()`, `@trace_pydanticai()` — each automatically recording an event (with model/provider/token/latency data populated where the underlying SDK exposes it) for calls made through the wrapped client/framework object, with no manual `log_event()`/`log_llm()` call required at the call site.
- **FR-012**: System MUST ship each SDK integration as a separate opt-in installable extra (e.g., `pip install nosql_trace[openai]`), such that importing the base library and using any non-instrumentation feature requires none of the seven third-party SDKs to be installed.
- **FR-013**: System MUST raise a clear, actionable error (naming the missing extra) if a user applies an auto-instrumentation decorator whose corresponding extra is not installed, rather than failing with an unrelated import error.
- **FR-014**: System MUST record the original exception from a decorated call as part of the traced event and re-raise it unchanged to the caller when the wrapped SDK call fails.
- **FR-015**: System MUST allow nested/composed auto-instrumentation decorators (e.g., an LLM-SDK decorator used inside a framework decorator's traced step) to each record their own span without producing duplicate top-level events or corrupting parent/child span relationships.

### Key Entities

- **Identity Fields**: `session_id`, `user_id`, `tenant_id`, `workflow_id` — optional, first-class, string-valued attributes attached to every event within a trace; used for backend-native filtering/grouping, not free-text metadata.
- **LLMUsage**: A structured sub-schema (`model`, `provider`, `prompt_tokens`, `completion_tokens`, `total_tokens`, `latency`, `cost`) attached to events logged via `log_llm()`; protected from truncation under size-guardrail pressure.
- **Dead-Letter Record**: An existing internal entity (event + failure reason) that this feature exposes publicly via `replay()`, `replay_errors()`, and `export_dead_letters()`, without changing its underlying storage.
- **Health Snapshot**: The point-in-time return value of `trace_health()` — pending/failed/retry counts, buffer size, oldest-event age — derived from existing internal counters, not new state.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A user can filter a backend's stored events by tenant, user, session, or workflow using a single indexed query, with query latency not materially different from an equivalent query on any other indexed field of the same collection/table size.
- **SC-002**: 100% of `log_llm()`-recorded token/cost/model/provider data survives delivery even when the accompanying `input`/`output` payload is large enough to trigger truncation.
- **SC-003**: An on-call engineer can determine buffer/delivery health and recover all dead-lettered events (or export them for inspection) using only the public API, with zero direct database or internal-module access.
- **SC-004**: A developer can add tracing to an existing OpenAI, Anthropic, LangChain, CrewAI, Agno, LlamaIndex, or PydanticAI integration by adding one decorator line per call site, with no other code changes required.
- **SC-005**: Installing the base library without any SDK extras adds zero new third-party runtime dependencies compared to the current release.

## Assumptions

- Identity fields are simple scalar (string) values; they are not validated against any external identity provider or schema — the library records what it is given.
- "Backend-native" indexing means using each backend's standard indexing primitive (MongoDB compound index, DynamoDB GSI); no new indexing abstraction is introduced beyond what each backend already supports.
- `cost` in `log_llm()` is a caller-supplied numeric value (or structured input/output cost breakdown); the library does not compute cost from token counts and provider pricing itself.
- The existing dead-letter storage, internal metrics counters (`_internal/metrics.py`), and dedup-by-event-id mechanism are stable enough to be wrapped by a public API without modification to their underlying behavior.
- "Error-classified" events for `replay_errors()` rely on the library's existing internal error classification; no new taxonomy of error types is introduced by this feature.
- Each SDK auto-instrumentation decorator is scoped to the minimum viable integration point for that SDK (e.g., wrapping the client/completion call), not a comprehensive instrumentation of every method the SDK exposes.
- Environment-based configuration (`configure_from_env()`), sampling, multi-sink fan-out, OpenTelemetry/OTLP export, async support, a trace viewer, and any search/query API are explicitly out of scope for this feature, per the source roadmap's own re-scoping notes.
