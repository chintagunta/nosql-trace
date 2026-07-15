# Phase 1 Data Model: Multi-Backend NoSQL Sink Support

## Config (extended from 001)

New/changed fields on the existing `Config` dataclass (`config.py`):

| Field | Type | Default | Notes |
|---|---|---|---|
| `backend` | `Literal["mongodb", "dynamodb"]` | `"mongodb"` | Selects which `SinkBackend` `configure()` wires up. Existing 001 deployments are unaffected (default preserves current behavior). |
| `max_field_bytes` | `int` | `64 * 1024` (mongodb) / `32 * 1024` (dynamodb) | Backend-aware default applied only if the caller didn't explicitly pass a value. |
| `max_doc_bytes` | `int` | `512 * 1024` (mongodb) / `380 * 1024` (dynamodb) | Same backend-aware default rule; 380KB leaves headroom under DynamoDB's 400KB hard item cap for attribute-name/type overhead. |
| `dynamo_table_name` | `str \| None` | `None` | Required when `backend="dynamodb"`; validated in `__post_init__`. |
| `dynamo_region` | `str \| None` | `None` | Passed to the boto3 client when set; otherwise boto3's normal region resolution (env var/config file) applies. |
| `dynamo_endpoint_url` | `str \| None` | `None` | Optional override, primarily for local DynamoDB / moto testing. |

**Validation rules** (in `__post_init__`, raising `ConfigurationError`
immediately — FR-008):
- `backend` must be one of the two supported literals; anything else fails
  immediately naming the invalid value and the supported options.
- When `backend == "mongodb"`: `mongo_uri`/`db_name` required (unchanged
  from 001).
- When `backend == "dynamodb"`: `dynamo_table_name` required; `mongo_uri`
  is not required in this case.
- Backend-specific settings for the *inactive* backend are accepted but
  ignored (per spec Assumptions), not validated.

## SinkBackend (Protocol, unchanged shape, new implementation)

`sink/base.py`'s `SinkBackend` Protocol from 001 (`write`, `ensure_indexes`)
is unchanged. This feature adds a `max_batch_size` characteristic (an
attribute or property, not part of the formal Protocol signature since it's
consumed by the worker, not the public API) so `FlushWorker` can ask each
sink how many rows it's safe to pop per delivery attempt.

| Sink | `max_batch_size` | Notes |
|---|---|---|
| `MongoSink` | `Config.batch_size` (default 500) | Unchanged from 001. |
| `DynamoSink` | `min(Config.batch_size, 25)` | 25 is DynamoDB's hard `batch_write_item` API limit. |

## DynamoSink (new)

`sink/dynamo_sink.py`. Maps a `LogEvent` to a DynamoDB item exactly the way
`MongoSink.to_mongo_doc()` maps it to a Mongo document, with `id` as the
item's partition key (attribute name `id`, not `_id` — DynamoDB has no
reserved id-attribute convention).

| LogEvent field | DynamoDB attribute | Notes |
|---|---|---|
| `id` | `id` (partition key, `S`) | Same ULID used across backends. |
| `ts` | `ts` (`S`, ISO-8601) | DynamoDB has no native datetime type. |
| all other fields | same names | `input`/`output`/`metadata` stored as DynamoDB `M` (map) attributes. |

**Write path**: `write(events)` groups events into sub-batches of at most
25 (DynamoDB's `batch_write_item` limit — see research.md), calls
`batch_write_item` per sub-batch, and retries any `UnprocessedItems`
returned in the response up to a small local retry count before treating
remaining unprocessed items as a transient `DeliveryError` for the worker's
existing backoff to handle.

## Relationship to 001 entities

`LogEvent`, `Trace`, `Span`, and the local `PendingLogRow`/dead-letter
buffer schema are **entirely unchanged** — this feature only adds a new
delivery target and backend-aware configuration, per FR-002/FR-009. The
buffer doesn't know or care which backend will eventually consume its rows.
