import time

import boto3
import pytest
from moto import mock_aws

from nosql_trace.config import Config
from nosql_trace.models import EventKind, LogEvent, utcnow
from nosql_trace.serialization import generate_ulid
from nosql_trace.sink.dynamo_sink import DynamoSink

TABLE_NAME = "agentlogs-ttl-test"


def make_event(**overrides):
    kwargs = dict(id=generate_ulid(), ts=utcnow(), kind=EventKind.TOOL_CALL, name="t")
    kwargs.update(overrides)
    return LogEvent(**kwargs)


@pytest.fixture
def dynamo_table():
    with mock_aws():
        client = boto3.client("dynamodb", region_name="us-east-1")
        client.create_table(
            TableName=TABLE_NAME,
            KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        yield client


def test_ttl_seconds_sets_expires_at_attribute(dynamo_table):
    config = Config(
        backend="dynamodb", dynamo_table_name=TABLE_NAME, dynamo_region="us-east-1", ttl_seconds=3600
    )
    sink = DynamoSink(config)
    event = make_event()
    before = time.time()
    sink.write([event])
    item = sink._table.get_item(Key={"id": event.id})["Item"]
    assert "expires_at" in item
    assert abs(int(item["expires_at"]) - (before + 3600)) < 10
    sink.close()


def test_no_ttl_seconds_omits_expires_at():
    with mock_aws():
        client = boto3.client("dynamodb", region_name="us-east-1")
        client.create_table(
            TableName=TABLE_NAME,
            KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        config = Config(backend="dynamodb", dynamo_table_name=TABLE_NAME, dynamo_region="us-east-1")
        sink = DynamoSink(config)
        event = make_event()
        sink.write([event])
        item = sink._table.get_item(Key={"id": event.id})["Item"]
        assert "expires_at" not in item
        sink.close()


def test_ensure_indexes_enables_ttl_and_is_idempotent(dynamo_table):
    config = Config(
        backend="dynamodb", dynamo_table_name=TABLE_NAME, dynamo_region="us-east-1", ttl_seconds=60
    )
    sink = DynamoSink(config)
    sink.ensure_indexes()
    description = dynamo_table.describe_time_to_live(TableName=TABLE_NAME)
    assert description["TimeToLiveDescription"]["AttributeName"] == "expires_at"
    assert description["TimeToLiveDescription"]["TimeToLiveStatus"] in ("ENABLED", "ENABLING")

    sink.ensure_indexes()  # must tolerate "already enabled" without raising
    sink.close()
