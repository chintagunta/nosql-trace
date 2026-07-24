# Feature Specification: agentlog — Durable Log Sink for Agentic Workflows

**Feature Branch**: `001-agentlog-mongo-sink`

**Created**: 2026-07-08

**Status**: Draft

**Input**: User description: "Build a python library for open source community that supports AWS Dynamo, mongo, and other nosql databases with the following specifications: agentlog — Durable MongoDB Log Sink for Agentic Workflows (v0.1 draft). Scope: log ingestion + durable buffering + batched flush to MongoDB only. No UI, no analytics, no tracing visualization."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Instrument an agent run without losing events (Priority: P1)

A developer building an AI agent adds a single `configure()` call and sprinkles
`log_event()` / `span()` calls through their tool-call and LLM-call code. Every
event the agent produces — including the moments right before a crash — ends
up durably recorded, so they can reconstruct exactly what the agent did.

**Why this priority**: This is the entire reason the library exists. Without
guaranteed capture of events (including through crashes and outages), the
library provides no more value than plain logging.

**Independent Test**: Configure the library against a database, run a
sequence of `log_event()`/`span()` calls, kill the process mid-run, restart a
new process pointed at the same local buffer location, and confirm all events
(pre- and post-crash) are eventually visible in the database with no
duplicates and no gaps.

**Acceptance Scenarios**:

1. **Given** the library is configured and the database is reachable, **When**
   a developer calls `log_event()` for a tool call, **Then** the event is
   visible in the database within the configured flush interval.
2. **Given** the database is temporarily unreachable, **When** events are
   logged, **Then** they are retained locally and automatically delivered
   once the database becomes reachable again, with no data loss.
3. **Given** the process is killed abruptly after events were logged but
   before they were flushed, **When** a new process starts and points at the
   same local buffer location, **Then** the unflushed events are recovered
   and delivered.

---

### User Story 2 - See a full call tree, not just a flat log (Priority: P2)

A developer wraps nested operations (an agent step that calls a tool that
calls an LLM) using `span()`/`traced()`. Every recorded event automatically
carries a trace identifier and a link to its parent step, so a reader can
reconstruct the full nested call tree for a single agent run afterward.

**Why this priority**: Flat, uncorrelated log lines are hard to debug agent
behavior from. Correlated traces are the main value-add over "just write to a
database yourself," but the library is still useful (P1) without this.

**Independent Test**: Wrap a nested sequence of operations with `span()`, log
child events inside the innermost block, and confirm each stored event
carries the correct trace id and parent-step link such that the original
nesting can be reconstructed from the stored records alone.

**Acceptance Scenarios**:

1. **Given** an outer `span()` is active, **When** a nested `span()` or
   `log_event()` runs inside it, **Then** the nested record is linked to the
   outer step as its parent.
2. **Given** a `span()` block raises an exception, **When** the block exits,
   **Then** the recorded event for that step reflects error status and the
   error detail.

---

### User Story 3 - Instrumentation never breaks the agent, even with huge payloads (Priority: P1)

A developer logs an LLM call whose prompt or response is very large (megabytes
of text/JSON). The library never lets this crash the agent, block its
execution measurably, or produce a database record that violates the
database's own size limits.

**Why this priority**: Agent payloads (prompts, tool outputs) are frequently
large and unpredictable in size. Without guardrails, the first large payload
would either crash the write path or violate database constraints, making the
library unsafe to adopt by default.

**Independent Test**: Log an event with an oversized input/output payload and
confirm the agent's own code is never blocked or raised into, and confirm the
stored record is within size limits (oversized fields truncated or dropped,
with that fact recorded on the event itself).

**Acceptance Scenarios**:

1. **Given** an event's input or output exceeds the configured per-field size
   limit, **When** it is logged, **Then** the stored value is truncated and
   the record indicates truncation occurred plus the original size.
2. **Given** an event still exceeds the overall per-record size limit after
   field truncation, **When** it is logged, **Then** input/output are dropped
   from the stored record (metadata and status are kept), and this is marked
   on the record.
3. **Given** any of the above, **When** the calling application code
   continues executing, **Then** it observes no exception, no unhandled
   error, and no measurable blocking on database I/O from the logging call
   itself.

---

### Edge Cases

- What happens when the local disk buffer fills up faster than the database
  can absorb events (sustained outage longer than local capacity allows)? →
  Oldest buffered events are discarded first, an operator-supplied callback is
  invoked so the drop is observable, and this is treated as a documented,
  bounded data-loss mode rather than a crash or unbounded disk growth.
- How does the system handle a record that is permanently rejected by the
  database (e.g., schema/validation error) rather than a transient outage? →
  The record is moved to a separate holding area after classification as
  non-retryable, instead of being retried forever and blocking newer events.
- How does the system handle the same event being delivered twice (e.g., a
  crash between successful delivery and local acknowledgment)? → The event
  carries a stable unique identifier so a duplicate delivery is a no-op, not a
  duplicate record.
- What happens if `configure()` is called a second time in the same process
  (e.g., a test harness reconfiguring the target database)? → The library
  cleanly drains and restarts internal delivery under the new configuration
  rather than leaving two competing delivery paths running.
- What happens on process exit (normal or via termination signal)? → A
  best-effort, time-bounded final delivery attempt is made for anything still
  buffered, without hanging process shutdown indefinitely.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The library MUST let a developer configure a target database
  connection and delivery behavior with a single call before any events are
  recorded.
- **FR-002**: The library MUST provide a function to record a single
  structured event (kind, name, input, output, metadata, duration, status,
  error) and return a unique identifier for that event.
- **FR-003**: The library MUST provide a way to mark the start and end of a
  named unit of work (a "span") such that duration and success/failure are
  captured automatically, including when the unit of work raises an error.
- **FR-004**: The library MUST provide a decorator form of the span
  mechanism for wrapping existing functions without modifying their bodies.
- **FR-005**: Events recorded within an active span MUST automatically be
  linked to that span (and, transitively, to its trace) without the caller
  having to pass identifiers explicitly, while still allowing explicit
  override.
- **FR-006**: The library MUST durably persist every recorded event to local
  storage before attempting delivery to the database, so events survive an
  abrupt process crash occurring after the event was recorded.
- **FR-007**: The library MUST recover and deliver any events left in local
  storage by a previous, abnormally-terminated process the next time a
  process starts against the same local storage location.
- **FR-008**: The library MUST deliver recorded events to the database in
  batches on a background schedule, without requiring the calling code to
  wait for network/database I/O.
- **FR-009**: The library MUST retry delivery of events after a transient
  delivery failure (e.g., temporary unreachability), using increasing wait
  times between attempts, without losing the events being retried.
- **FR-010**: The library MUST distinguish transient delivery failures from
  permanent ones (e.g., a malformed/rejected record) and MUST NOT retry
  permanent failures indefinitely; permanently-failing records MUST be set
  aside separately from the live queue.
- **FR-011**: The library MUST enforce a configurable maximum size for
  individual event fields (input/output), truncating oversized values and
  recording that truncation occurred plus the original size.
- **FR-012**: The library MUST enforce a configurable maximum overall record
  size; if a record still exceeds it after field truncation, input/output
  MUST be dropped from the record while metadata, name, and status are
  retained, and the drop MUST be recorded on the event.
- **FR-013**: The library MUST enforce a configurable cap on total local
  buffer storage; when exceeded, the oldest not-yet-delivered events MUST be
  discarded first, and an operator-supplied hook MUST be invoked so the drop
  is observable.
- **FR-014**: By default, no failure inside the logging/delivery path
  (configuration errors aside) MUST raise an exception into the calling
  application's code path.
- **FR-015**: The library MUST provide a manual, blocking "flush now"
  operation so callers in environments without reliable shutdown hooks
  (e.g., serverless) can force delivery before the process ends.
- **FR-016**: On normal process exit or termination signal, the library MUST
  attempt one final, time-bounded delivery of any buffered events before the
  process exits.
- **FR-017**: Delivering the same event twice (e.g., after a crash between
  successful delivery and local acknowledgment) MUST NOT create a duplicate
  record in the database.
- **FR-018**: The library's storage and delivery mechanisms MUST be defined
  behind swappable interfaces so that the local buffering mechanism and the
  destination database can each be replaced independently without changing
  the public event-recording API.

### Key Entities

- **Log Event**: A single recorded occurrence in an agent's execution (an
  LLM call, tool call, agent step, or custom event). Carries a unique id,
  timestamp, kind, an optional trace/span/parent-span linkage, a name, input
  and output payloads, free-form metadata, a duration, and a status (ok or
  error) with optional error detail.
- **Trace**: The set of all events sharing a trace identifier, representing
  one end-to-end agent run.
- **Span**: A named unit of work within a trace with a start and end,
  producing one Log Event on completion and establishing parent/child
  relationships for events recorded during its execution.
- **Delivery Failure Record**: An event that could not be delivered to the
  database after exhausting retries, held separately for inspection rather
  than retried forever.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: An event recorded while the database is reachable appears in
  the database within the configured flush interval (default: a few seconds)
  in over 99% of cases under normal operation.
- **SC-002**: Zero events are lost across a simulated process crash occurring
  after the event was recorded but before it was delivered, verified by
  comparing events recorded vs. events eventually present in the database.
- **SC-003**: An oversized event never causes the calling application to
  raise an exception, hang, or crash; 100% of oversized events are either
  truncated or reduced to metadata-only, and this is visible on the stored
  record.
- **SC-004**: During a sustained simulated database outage, the calling
  application's own logging calls remain fast (no added blocking on
  database I/O) for the entire duration of the outage.
- **SC-005**: After a sustained outage exceeding local storage capacity,
  data loss is limited to the oldest events beyond capacity, and every
  discarded event is observable via the configured drop notification —
  never a silent, unbounded loss.
- **SC-006**: A developer can reconstruct the full nested call tree of a
  single agent run purely from the stored records (trace/parent-span
  linkage), without any additional out-of-band information.

## Assumptions

- **Scope of this release (v0.1) is MongoDB only.** The originating request
  mentions broader NoSQL support (e.g., AWS DynamoDB); the detailed
  specification provided explicitly scopes this version to a MongoDB
  destination. This spec treats multi-database support as a future
  extension enabled by the swappable storage/delivery interfaces (FR-018),
  not as in-scope work for this feature.
- No UI, analytics, or trace-visualization surface is in scope; this feature
  covers ingestion, durable buffering, and delivery only.
- The library is used as an embedded dependency inside a host application's
  process (not as a standalone service), so "the caller" throughout this spec
  means the host application's own code.
- Default behavior favors availability of the host application over
  completeness of logging: logging failures are swallowed by default rather
  than propagated, and bounded data loss under sustained outage is an
  accepted, documented trade-off rather than a defect.
- Local buffering happens per host process; multiple processes on the same
  machine do not share a single buffer during normal operation, only during
  crash recovery of a previous process's leftover buffer.
