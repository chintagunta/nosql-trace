# Phase 0 Research: agentlog

All Technical Context items are resolved (no NEEDS CLARIFICATION remain).
This records the decisions that had real alternatives worth weighing.

## Decision: Validation without pydantic

- **Decision**: Use a stdlib `dataclass` for `LogEvent` with a small manual
  `__post_init__` validation (kind is a valid `EventKind`, `status` in
  `{"ok","error"}`, required fields present).
- **Rationale**: User explicitly asked for minimal dependencies. Pydantic
  buys declarative validation and JSON schema generation, but this project
  has a fixed, small event schema — hand validation is a few lines and
  removes a dependency plus its C-extension build overhead.
- **Alternatives considered**: `pydantic` (original detailed spec used it;
  rejected for the dependency cost given explicit minimal-deps instruction);
  plain `dict` with no schema (rejected — loses type safety / IDE support
  that the spec's data model relies on).

## Decision: Serialization without orjson

- **Decision**: Use stdlib `json` module in `serialization.py`, with a
  `default=str` fallback for datetimes, in `sanitize_event()`.
- **Rationale**: orjson is faster but is a compiled dependency; stdlib json
  is fast enough for the target rate (5k events/sec is well within stdlib
  json's throughput for small-to-medium dict payloads) and keeps the
  dependency count at just `pymongo`.
- **Alternatives considered**: `orjson` (rejected per minimal-deps
  instruction — revisit only if `bench_latency.py` shows JSON serialization,
  not SQLite insert, is the dominant cost).

## Decision: ULID generation without a library

- **Decision**: Implement a minimal ULID generator in `serialization.py`:
  48-bit millisecond timestamp + 80 bits from `os.urandom`, Crockford
  base32-encoded — no monotonicity guarantee beyond millisecond resolution
  (acceptable; `seq` in SQLite, not the ULID, is the authoritative FIFO
  order per spec Section 5.1).
- **Rationale**: `python-ulid` is a tiny dependency for a ~15-line algorithm;
  removing it keeps runtime dependencies at just `pymongo`.
- **Alternatives considered**: stdlib `uuid.uuid4()` (rejected — spec calls
  for ULIDs specifically so `_id` values sort roughly by creation time in
  Mongo, which plain UUIDs don't); `python-ulid` package (rejected per
  minimal-deps instruction).

## Decision: SQLite for the durable local buffer

- **Decision**: stdlib `sqlite3`, WAL mode, one file per process
  (`buffer_{pid}.db`), per spec Section 5.
- **Rationale**: Already stdlib (zero new dependency), gives per-call durable
  commits without a full fsync-per-row cost in WAL mode, and file-based
  storage makes crash recovery (glob + re-adopt stale files) straightforward.
- **Alternatives considered**: in-memory queue only (rejected — spec
  requires crash durability); a Rust/PyO3-backed buffer (spec explicitly
  defers this to a future swap behind `BufferBackend`, only if benchmarks
  show SQLite insert cost is the bottleneck).

## Decision: Testing MongoDB integration without a live cluster requirement

- **Decision**: `mongomock` as a dev-only dependency for the default test
  run; integration tests parametrized to run against a real MongoDB
  (`MONGO_TEST_URI` env var) when available, e.g. in CI with a Mongo service
  container.
- **Rationale**: Constitution Principle IV requires integration tests for
  Mongo-touching code; requiring a live Mongo for every local test run is
  poor developer experience. `mongomock` covers insert/duplicate-key
  semantics closely enough for unit-level integration coverage; a real-Mongo
  opt-in path satisfies "mocks alone are not sufficient proof" by making the
  real-backend run available and expected in CI.
- **Alternatives considered**: Testcontainers-spun real MongoDB for every
  test run (rejected as a default — heavier dependency and CI/local setup
  cost; kept as the opt-in real-Mongo path instead); no Mongo testing at all
  (rejected — violates Principle IV).

## Decision: Retry/backoff and circuit breaker are hand-rolled, not a library

- **Decision**: Implement exponential backoff (`min(base * 2**attempt,
  max)`) and a simple consecutive-failure counter for the circuit breaker
  directly in `flush_worker.py`.
- **Rationale**: The full algorithm is spec'd exactly (Section 6) and is a
  few lines; a retry library (e.g. `tenacity`) would add a dependency for
  logic simple enough to hand-write and unit test directly.
- **Alternatives considered**: `tenacity` (rejected per minimal-deps
  instruction).
