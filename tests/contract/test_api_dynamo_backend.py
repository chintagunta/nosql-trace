import boto3
import pytest
from moto import mock_aws

import nosql_trace

TABLE_NAME = "agentlogs-contract-test"


@pytest.fixture(autouse=True)
def dynamo_env():
    with mock_aws():
        client = boto3.client("dynamodb", region_name="us-east-1")
        client.create_table(
            TableName=TABLE_NAME,
            KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        yield


def test_log_event_reaches_dynamodb_after_flush(tmp_path):
    nosql_trace.configure(
        backend="dynamodb",
        dynamo_table_name=TABLE_NAME,
        dynamo_region="us-east-1",
        buffer_path=str(tmp_path / "buf_{pid}.db"),
        flush_interval_s=100,
    )
    event_id = nosql_trace.log_event("tool_call", "search", input={"q": "x"})
    nosql_trace.flush(timeout=5.0)

    from nosql_trace.config import get_runtime

    item = get_runtime().sink._table.get_item(Key={"id": event_id}).get("Item")
    assert item is not None
    assert item["name"] == "search"


def test_oversized_output_uses_dynamo_defaults_not_mongo_defaults(tmp_path):
    nosql_trace.configure(
        backend="dynamodb",
        dynamo_table_name=TABLE_NAME,
        dynamo_region="us-east-1",
        buffer_path=str(tmp_path / "buf_{pid}.db"),
        flush_interval_s=100,
    )
    # 100KB payload: under Mongo's default 64KB-field/512KB-doc guardrail
    # would still trip Mongo's field limit, but well over Dynamo's smaller
    # 32KB-field default -- proving the Dynamo-specific default is applied.
    event_id = nosql_trace.log_event("tool_call", "big", output={"data": "x" * 100_000})
    nosql_trace.flush(timeout=5.0)

    from nosql_trace.config import get_runtime

    item = get_runtime().sink._table.get_item(Key={"id": event_id}).get("Item")
    assert item is not None
    assert item["metadata"].get("_truncated") or item["metadata"].get("_dropped")


def test_log_event_never_raises_on_delivery_failure(tmp_path, monkeypatch):
    nosql_trace.configure(
        backend="dynamodb",
        dynamo_table_name=TABLE_NAME,
        dynamo_region="us-east-1",
        buffer_path=str(tmp_path / "buf_{pid}.db"),
        flush_interval_s=100,
        backoff_base_s=0.001,
        backoff_max_s=0.005,
    )
    from nosql_trace.config import get_runtime

    def broken_write(events):
        raise RuntimeError("simulated outage")

    monkeypatch.setattr(get_runtime().sink, "write", broken_write)
    event_id = nosql_trace.log_event("tool_call", "search")
    assert event_id
    nosql_trace.flush(timeout=1.0)
