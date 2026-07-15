# Quickstart / Validation Guide: Multi-Backend NoSQL Sink Support

## Prerequisites

- Everything from 001's quickstart.md, plus:
- For DynamoDB tests: nothing extra by default (`moto` runs in-process).
  For real-AWS validation, valid AWS credentials and `DYNAMO_TEST_TABLE`
  set (plus `AWS_REGION`).

## Setup

```bash
uv sync --dev
```

## Run the test suite

```bash
uv run pytest tests/unit tests/contract tests/integration     # moto + mongomock by default
DYNAMO_TEST_TABLE="agentlogs-it" AWS_REGION="us-east-1" uv run pytest tests/integration/test_dynamo_sink.py  # real AWS opt-in
```

Expected: all tests pass, including backend-selection validation (User
Story 3) and DynamoDB durability/dedup/guardrail behavior (User Story 1).

## Manual end-to-end validation — DynamoDB backend (proves User Story 1)

```python
import nosqlsink

nosqlsink.configure(
    backend="dynamodb",
    dynamo_table_name="agentlog_demo",
    dynamo_region="us-east-1",
    buffer_path="./.nosqlsink/demo_{pid}.db",
)

with nosqlsink.span("run-agent", kind=nosqlsink.EventKind.AGENT_STEP):
    nosqlsink.log_event("tool_call", "search_web", input={"q": "weather"})

nosqlsink.flush(timeout=5.0)
```

1. Run the script above against a real or local DynamoDB table.
2. Scan the `agentlog_demo` table — expect two items, same parent-linkage
   relationship as the MongoDB quickstart (001).
3. Kill a second run mid-way (before `flush()`), start a fresh process
   pointed at the same `buffer_path` pattern — expect the interrupted run's
   events to appear in the table once the new process's worker starts,
   exactly as in 001's crash-recovery validation.

## Oversized payload validation on DynamoDB (proves FR-004)

```python
nosqlsink.log_event("tool_call", "big_result", output={"data": "x" * 500_000})
```

Expect: no exception; the stored item's `metadata` shows `_truncated` or
`_dropped` — using DynamoDB's smaller default limits (see data-model.md),
not the Mongo defaults, even though this same payload might have passed
through unmodified against the Mongo backend.

## Backend-selection validation errors (proves User Story 3)

```python
import nosqlsink
try:
    nosqlsink.configure(backend="redis")
except Exception as exc:
    print(exc)  # expect: names "redis" as invalid, lists supported backends

try:
    nosqlsink.configure(backend="dynamodb")  # missing dynamo_table_name
except Exception as exc:
    print(exc)  # expect: names dynamo_table_name as missing
```

## Mongo-flavor compatibility validation (proves User Story 2)

Point `mongo_uri` at a DocumentDB / Cosmos DB Mongo API / FerretDB
instance instead of vanilla MongoDB:

```python
nosqlsink.configure(
    backend="mongodb",
    mongo_uri="<connection string for the compatible flavor>",
    db_name="agentlog_demo",
)
nosqlsink.log_event("tool_call", "search_web")
nosqlsink.flush(timeout=5.0)
```

Expect: events delivered successfully; if the flavor rejects a specific
index option during `ensure_indexes()`, `configure()` still succeeds (the
gap is recorded, not raised) per FR-007.
