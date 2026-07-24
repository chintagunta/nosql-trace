# Phase 0 Research: Multi-Backend NoSQL Sink Support

## Decision: Dedup-on-retry via idempotent overwrite, not conditional write

- **Decision**: `DynamoSink.write()` uses `batch_write_item` with a plain
  `PutRequest` per item (no `ConditionExpression`). A retried delivery of an
  already-stored event overwrites the item with byte-identical content
  (same event id = same partition key, same attributes), so the end state
  is indistinguishable from "no duplicate" — satisfying FR-003 without a
  conditional write.
- **Rationale**: The spec's assumption section proposed a conditional write
  keyed on the event id; that's the more literal analogue of MongoDB's
  duplicate-key rejection, but `batch_write_item` doesn't support per-item
  condition expressions at all (only `put_item`/`update_item` do), which
  would force one round-trip per item instead of batches of up to 25 —
  giving up the batching that makes the flush worker efficient. Since the
  retried payload is always identical to the first attempt (same
  `LogEvent`, re-serialized), an unconditional overwrite is safe and
  strictly simpler.
- **Alternatives considered**: Per-item conditional `put_item` with
  `attribute_not_exists(id)` (rejected — forces one API call per item,
  defeating `batch_write_item`'s purpose, for no behavioral gain given
  identical retry payloads); read-before-write dedup check (rejected —
  doubles API calls and still races under concurrent flush attempts).

## Decision: Per-backend size guardrail defaults, not one shared default

- **Decision**: `Config` gains a `backend: Literal["mongodb", "dynamodb"]`
  field (default `"mongodb"`, preserving 001's behavior unchanged). When
  `backend="dynamodb"` and the caller hasn't explicitly overridden
  `max_field_bytes`/`max_doc_bytes`, `configure()` applies DynamoDB-safe
  defaults (`max_doc_bytes` default lowered to safely fit under DynamoDB's
  400KB item limit, accounting for attribute-name/type overhead) instead of
  the Mongo defaults (512KB).
- **Rationale**: Reusing the Mongo default of 512KB would let a batch of
  events pass local sanitization only to be rejected outright by
  DynamoDB's hard 400KB item cap — a delivery failure the guardrails exist
  specifically to prevent. Per-backend defaults keep FR-004 satisfied
  without asking the caller to know DynamoDB's limits.
- **Alternatives considered**: Single shared default sized for the smaller
  limit (rejected — unnecessarily truncates larger Mongo-bound payloads
  that would fit comfortably in Mongo's 16MB hard limit); requiring the
  caller to always set `max_doc_bytes` explicitly for DynamoDB (rejected —
  contradicts the "safe by default" principle established in 001).

## Decision: Flush worker caps effective batch size per backend

- **Decision**: `FlushWorker` asks the active sink for its own max batch
  size (a new small `max_batch_size` attribute/property on `SinkBackend`
  implementations, defaulting to `Config.batch_size` for Mongo and hard-set
  to DynamoDB's API limit of 25 for `DynamoSink`) and never pops more than
  that many rows from the buffer per delivery attempt.
- **Rationale**: DynamoDB's `batch_write_item` hard-fails with more than 25
  items in one call; capping locally avoids that entirely rather than
  handling it as a per-call error.
- **Alternatives considered**: Splitting one worker batch into multiple
  25-item sub-batches internally within `DynamoSink.write()` (considered
  viable — kept as the actual mechanism used per-call, see data-model.md;
  the worker-level cap is an additional simplification so requeue/ack logic
  still operates on the granularity the buffer already understands, one
  `pop_batch()`/`ack()` pair per delivery attempt, same as 001).

## Decision: DynamoDB error classification (transient vs permanent)

- **Decision**: Throttling (`ProvisionedThroughputExceededException`) and
  unprocessed items returned by `batch_write_item` are transient (matching
  spec Edge Cases); `ValidationException`, `AccessDeniedException`, and
  `ResourceNotFoundException` (bad table name) are permanent.
- **Rationale**: Mirrors the transient/permanent split already implemented
  for MongoDB (network/timeout vs validation/auth) so the same
  `FlushWorker` retry/backoff/circuit-breaker/dead-letter logic from 001
  applies unchanged — no new error-handling code path needed in the worker.
- **Alternatives considered**: Treating all Dynamo errors as transient
  (rejected — a bad table name would retry forever instead of dead-lettering).

## Decision: `boto3` as a regular dependency, not an optional extra

- **Decision**: Add `boto3` to `dependencies` alongside `pymongo`, rather
  than gating it behind an installable extra (e.g. `nosqlsink[dynamodb]`).
- **Rationale**: User's original minimal-dependency mandate (from 001) was
  about avoiding *unnecessary* dependencies (pydantic, orjson, retry libs)
  for logic that's simple to hand-write — it wasn't about avoiding the
  actual database drivers a multi-backend library needs to talk to those
  databases. An extras-based split is the more scalable long-term answer as
  more backends are added, but is a packaging concern, not a functional one;
  deferred to when a third backend makes the "always install every driver"
  cost noticeable.
- **Alternatives considered**: `nosqlsink[dynamodb]`/`nosqlsink[mongodb]`
  extras now (rejected for this feature — adds packaging complexity for a
  two-backend library; revisit once a third backend lands).

## Decision: `moto` for DynamoDB integration tests

- **Decision**: `moto`'s DynamoDB mock, used the same way `mongomock` is
  used for Mongo in 001 — dev-only dependency, default test path, with a
  real-AWS opt-in via an environment variable for CI.
- **Rationale**: Directly mirrors the 001 testing decision (research.md's
  "Testing MongoDB integration" entry) for consistency and for the same
  developer-experience reason (no live AWS account needed to run the suite
  locally).
- **Alternatives considered**: Requiring real DynamoDB (e.g. via
  Testcontainers/localstack) for every test run (rejected as default, same
  reasoning as 001's Mongo decision).

## Decision: Mongo-flavor compatibility needs no new sink code

- **Decision**: DocumentDB, Cosmos DB's Mongo API, and FerretDB are
  supported purely by pointing `mongo_uri` at them — `MongoSink` is
  unchanged except `ensure_indexes()` now catches and logs (via the
  existing local `_internal/metrics.py` counters plus a debug-level log,
  not a raised error) any index-creation call that a given flavor rejects
  as unsupported, so setup doesn't hard-fail on a graceful-degradation
  feature gap (FR-007).
- **Rationale**: These flavors implement the MongoDB wire protocol that
  `pymongo`/`MongoSink` already speak; the only real risk is a specific
  index option (e.g. TTL indexes are unsupported on some Cosmos DB
  configurations) causing `ensure_indexes()` to raise and block
  `configure()` entirely, which is disproportionate to a non-critical
  setup step.
- **Alternatives considered**: A separate sink per flavor (rejected — no
  functional difference from `MongoSink` for the write path itself, would
  just be duplicated code); failing configuration hard on any index error
  (rejected — violates FR-007 explicitly).
