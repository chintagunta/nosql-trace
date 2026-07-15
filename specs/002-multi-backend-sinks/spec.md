# Feature Specification: Multi-Backend NoSQL Sink Support

**Feature Branch**: `002-multi-backend-sinks`

**Created**: 2026-07-08

**Status**: Draft

**Input**: User description: "Extend nosqlsink to support additional NoSQL
backends beyond MongoDB, starting with AWS DynamoDB as a second sink
implementation, and support for MongoDB-API-compatible flavors (Amazon
DocumentDB, Azure Cosmos DB Mongo API, FerretDB) via the existing Mongo
sink. Users should be able to configure a backend and get the same
durable-buffer/crash-recovery/retry/guardrail behavior regardless of which
backend they choose. DynamoDB has different constraints than MongoDB (item
size limit, write API shape, duplicate-handling semantics) so size
guardrails and dedup-on-retry behavior need per-backend handling. Additive
to the existing pluggable sink design from the durable Mongo sink feature
(specs/001-agentlog-mongo-sink/) — no breaking changes to the public API
(log/span/trace/flush stay the same), just a new destination option plus a
way to select which one is active."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Point the same instrumentation at DynamoDB instead of MongoDB (Priority: P1)

A developer already using the library with MongoDB (or starting fresh)
wants to send agent events to AWS DynamoDB instead — same calls
(`log_event()`, `span()`, `traced()`) in their code, just a different
destination selected at configuration time.

**Why this priority**: This is the core value of the feature — proving the
destination is truly swappable without touching instrumentation code is
what justifies the pluggable-sink design from the original feature.

**Independent Test**: Configure the library selecting the DynamoDB
destination, log a sequence of events (including a crash-and-recover
sequence as in the original Mongo feature), and confirm every event
eventually appears as an item in the configured DynamoDB table with no
duplicates and no gaps — using the exact same calling code that worked
against MongoDB.

**Acceptance Scenarios**:

1. **Given** the library is configured to use the DynamoDB destination,
   **When** a developer calls `log_event()`, **Then** the event is durably
   buffered locally first (same as the MongoDB path) and later appears as
   an item in the configured table.
2. **Given** DynamoDB is temporarily unreachable or throttling requests,
   **When** events are logged, **Then** they are retained locally and
   delivered automatically once writes start succeeding again, with no
   data loss — matching the existing MongoDB outage behavior.
3. **Given** a process is killed after events were logged but before they
   were delivered to DynamoDB, **When** a new process starts against the
   same local buffer location, **Then** the unflushed events are recovered
   and delivered, exactly as with the MongoDB destination.
4. **Given** the same event is delivered to DynamoDB twice (e.g., a crash
   between successful delivery and local acknowledgment), **When** the
   duplicate delivery happens, **Then** it does not create a duplicate item.

---

### User Story 2 - Use a MongoDB-API-compatible database without any code change (Priority: P2)

A developer runs a MongoDB-wire-protocol-compatible database (Amazon
DocumentDB, Azure Cosmos DB's Mongo API, or FerretDB) instead of vanilla
MongoDB, and wants the existing MongoDB destination to work against it
without needing a different destination option.

**Why this priority**: Broadens reach to teams already standardized on a
Mongo-compatible managed service, but it's lower risk/effort than the new
DynamoDB destination since the existing MongoDB path already speaks the
wire protocol these services implement.

**Independent Test**: Point the existing MongoDB destination's connection
string at a DocumentDB/Cosmos-Mongo-API/FerretDB instance and confirm
events are delivered and indexes are created successfully, with any
documented feature gaps (e.g., an index option unsupported by that flavor)
degrading gracefully rather than crashing configuration.

**Acceptance Scenarios**:

1. **Given** a connection string pointing at a MongoDB-API-compatible
   database, **When** the library is configured, **Then** it connects and
   delivers events successfully without requiring a different destination
   option.
2. **Given** that compatible database doesn't support a specific optional
   feature (e.g., a particular index option), **When** the library
   attempts to set that feature up, **Then** it logs/records the gap and
   continues operating rather than failing configuration entirely.

---

### User Story 3 - Choose the destination explicitly and get a clear error for an unsupported one (Priority: P3)

A developer configuring the library for the first time wants to explicitly
state which destination (MongoDB or DynamoDB) they're using, and get an
immediate, clear error if they misconfigure it (e.g., typo the destination
name, or supply DynamoDB settings while selecting MongoDB).

**Why this priority**: Good error messages reduce onboarding friction, but
this is a refinement of configuration validation rather than new delivery
behavior — the two higher-priority stories work even with a minimal
"reasonable defaults" validation approach.

**Independent Test**: Attempt to configure the library with an invalid or
mismatched destination selection and confirm a clear, immediate error is
raised at configuration time (not discovered later during background
delivery).

**Acceptance Scenarios**:

1. **Given** an unrecognized destination name is supplied, **When**
   configuration is attempted, **Then** it fails immediately with a message
   naming the invalid value and the supported options.
2. **Given** settings required for one destination (e.g., a table name) are
   missing while that destination is selected, **When** configuration is
   attempted, **Then** it fails immediately with a message naming the
   missing setting.

---

### Edge Cases

- What happens to an event whose payload fits under MongoDB's size limits
  but exceeds DynamoDB's smaller item-size limit? → The size guardrails
  apply the active destination's own limits, so an event that would have
  passed through unmodified on MongoDB may still be truncated/dropped on
  DynamoDB — this is expected, not a bug, and must be clearly documented so
  it isn't a surprise when switching destinations.
- What happens when a developer switches an existing deployment from
  MongoDB to DynamoDB (or vice versa) with events still sitting in the
  local buffer from before the switch? → Buffered events are delivered to
  whichever destination is configured at the time of delivery; switching
  destinations does not retroactively re-route already-buffered events to
  a different destination than the one active when they flush.
- How does duplicate-delivery detection work on DynamoDB, which doesn't
  have the same "duplicate key error" behavior as MongoDB's `insert_many`?
  → The same stable event identifier used for MongoDB is used as the item's
  key on DynamoDB, and delivery uses a conditional write so a retried
  delivery of an already-stored event is a no-op rather than an error or a
  duplicate.
- What happens if DynamoDB throttles a batch write (partial success)? →
  Successfully written items are acknowledged; throttled/unprocessed items
  in the same batch are treated as a transient failure and retried, matching
  the existing transient-vs-permanent classification from the original
  retry/backoff behavior.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The library MUST let a developer select which destination
  (MongoDB or DynamoDB) is active as part of the same single configuration
  call already used for MongoDB.
- **FR-002**: Events sent to the DynamoDB destination MUST go through the
  same durable local buffering, crash recovery, batched delivery, and
  retry/backoff behavior already guaranteed for the MongoDB destination.
- **FR-003**: Delivering the same event to DynamoDB more than once (e.g.,
  after a crash between successful delivery and local acknowledgment) MUST
  NOT create a duplicate item.
- **FR-004**: The library MUST enforce DynamoDB's own item-size guardrails
  (smaller than MongoDB's) when the DynamoDB destination is active, using
  the same truncate-then-drop strategy already defined for oversized
  fields, so an oversized payload never fails a write or blocks the caller.
- **FR-005**: The library MUST classify DynamoDB throttling and transient
  errors as retryable (matching existing backoff/circuit-breaker behavior)
  and DynamoDB validation/permission errors as non-retryable (moved to the
  existing dead-letter mechanism), mirroring the MongoDB error
  classification approach.
- **FR-006**: The library MUST continue supporting MongoDB-API-compatible
  destinations (Amazon DocumentDB, Azure Cosmos DB's Mongo API, FerretDB)
  through the existing MongoDB destination, without requiring a separate
  destination option for them.
- **FR-007**: If a MongoDB-API-compatible destination doesn't support an
  optional setup feature (e.g., a specific index option), the library MUST
  continue operating (events still flow) rather than failing configuration
  entirely, while making the unsupported feature's gap visible rather than
  silently doing nothing.
- **FR-008**: The library MUST validate the destination selection and its
  required settings at configuration time, failing immediately and clearly
  (naming the problem) rather than surfacing a delivery failure later on
  the background worker.
- **FR-009**: Selecting the DynamoDB destination MUST NOT change the
  public event-recording API (`log_event()`, `span()`, `traced()`,
  `flush()`) — existing MongoDB-based instrumentation code must work
  unchanged after switching destinations.
- **FR-010**: When switching an existing deployment's destination
  configuration, any events already sitting in the local buffer MUST be
  delivered to whichever destination is active at the time they are
  flushed (no retroactive re-routing of already-buffered events).

### Key Entities

- **Destination**: The configured delivery target for events — either
  MongoDB (including MongoDB-API-compatible services) or DynamoDB. Each
  destination has its own connection settings, item/record size limits,
  and error-classification rules, but honors the same overall delivery
  contract (durable buffering, retry, dedup, size guardrails).
- **Log Event**: Unchanged from the original feature — a single recorded
  occurrence in an agent's execution. Its identifier is now also the item
  key used for deduplication on the DynamoDB destination.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Existing instrumentation code (`log_event()`/`span()`/
  `traced()` calls) requires zero changes when a deployment switches its
  configured destination from MongoDB to DynamoDB or back.
- **SC-002**: Zero events are lost across a simulated process crash when
  using the DynamoDB destination, matching the zero-loss guarantee already
  proven for the MongoDB destination.
- **SC-003**: An oversized event on the DynamoDB destination never causes
  the calling application to raise an exception, hang, or crash — 100% of
  such events are truncated or reduced per DynamoDB's own size limit.
- **SC-004**: A developer pointing the MongoDB destination's connection
  string at a MongoDB-API-compatible database (DocumentDB, Cosmos DB Mongo
  API, or FerretDB) can deliver events successfully without additional
  code changes.
- **SC-005**: Misconfiguring the destination selection (invalid name or
  missing required setting) is caught at configuration time in 100% of
  cases, never discovered later via a silent delivery failure.

## Assumptions

- **DynamoDB dedup mechanism**: Since DynamoDB has no native "duplicate key
  on insert" behavior like MongoDB's `insert_many`, deduplication on retry
  is achieved via a conditional write keyed on the event's existing stable
  identifier (already used as the MongoDB `_id`) — a retried delivery of an
  already-stored event becomes a no-op rather than an error.
- **Destination selection shape**: A single explicit setting (e.g., "which
  destination") is added to the existing configuration call, alongside
  destination-specific settings (connection details, table/collection
  name) that only apply when that destination is selected. Unused
  destination-specific settings are simply ignored rather than required.
- **MongoDB-API-compatible flavors need no new code**, only documentation
  and validation, because they already speak the MongoDB wire protocol the
  existing MongoDB destination uses — the only functional requirement is
  graceful handling of any feature that a given flavor doesn't support
  (FR-007), not a new integration path.
- **No dual-destination fan-out in this version**: an event is delivered to
  exactly one destination (whichever is configured), not broadcast to
  multiple destinations simultaneously — that is out of scope here.
- **Additional NoSQL backends beyond DynamoDB and Mongo-API-compatible
  flavors** (e.g., Cassandra, Redis) are out of scope for this feature;
  the destination concept is designed to extend to them later without
  further public API changes, per the existing pluggable design.
