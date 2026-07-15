# Public API Contract Update: Multi-Backend NoSQL Sink Support

This extends `specs/001-agentlog-mongo-sink/contracts/public-api.md`.
`log_event`, `span`, `traced`, `flush`, `EventKind`, `LogEvent` are
**unchanged** (FR-009) — this update only adds new `configure()` parameters.

```python
def configure(
    *,
    backend: Literal["mongodb", "dynamodb"] = "mongodb",

    # mongodb (used when backend="mongodb"; also covers Mongo-API-compatible
    # flavors — DocumentDB, Cosmos DB Mongo API, FerretDB — via mongo_uri)
    mongo_uri: str | None = None,
    db_name: str | None = None,
    collection_name: str = "agent_logs",

    # dynamodb (used when backend="dynamodb")
    dynamo_table_name: str | None = None,
    dynamo_region: str | None = None,
    dynamo_endpoint_url: str | None = None,

    # buffer / flush worker / behavior: unchanged from 001, but
    # max_field_bytes/max_doc_bytes now default per-backend (see data-model.md)
    **kwargs,
) -> None:
    """Raises ConfigurationError immediately (FR-008) if:
    - backend is not "mongodb" or "dynamodb"
    - backend="mongodb" and mongo_uri/db_name are missing
    - backend="dynamodb" and dynamo_table_name is missing
    Settings for the inactive backend are accepted but ignored."""
```

## Behavioral guarantees (contract, not just signature)

1. **Backend swap is instrumentation-transparent** (SC-001): switching
   `backend` between calls to `configure()` requires zero changes to
   `log_event()`/`span()`/`traced()` call sites.
2. **Same durability/retry/dedup guarantees regardless of backend**
   (FR-002, FR-003, FR-005): everything in 001's contract's "Behavioral
   guarantees" section 1-4 (no exceptions from the hot path, at-least-once
   delivery with no visible duplicates, FIFO-ish delivery, bounded caller
   latency) holds for `backend="dynamodb"` exactly as it does for
   `"mongodb"`.
3. **Size guardrails are backend-appropriate by default** (FR-004): an
   event within Mongo's default limits but over DynamoDB's is only
   truncated/dropped when DynamoDB is the active backend — this is
   expected per-backend behavior, not a bug (see spec.md Edge Cases).
4. **Config-time validation, not delivery-time surprise** (FR-008): an
   invalid `backend` value or a missing backend-required setting raises
   from `configure()` itself, never discovered later via a silent
   background-worker failure.
5. **Already-buffered events follow the destination active at flush time**
   (FR-010): switching `backend` via a fresh `configure()` call does not
   re-route events already sitting in the local buffer from before the
   switch to a different destination retroactively.

## Out of scope for this contract

- Fan-out to multiple destinations simultaneously (spec.md Assumptions).
- Any NoSQL backend beyond MongoDB (+ wire-compatible flavors) and
  DynamoDB in this version.
