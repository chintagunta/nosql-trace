import boto3
import pytest
from moto import mock_aws

from nosql_trace.config import Config
from nosql_trace.models import EventKind, LogEvent, utcnow
from nosql_trace.serialization import generate_ulid
from nosql_trace.sink.dynamo_sink import DynamoSink

TABLE_NAME = "agentlogs-test"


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
        yield


@pytest.fixture
def sink(dynamo_table):
    config = Config(backend="dynamodb", dynamo_table_name=TABLE_NAME, dynamo_region="us-east-1")
    s = DynamoSink(config)
    yield s
    s.close()


def test_write_small_batch(sink):
    events = [make_event(), make_event()]
    sink.write(events)
    resp = sink._table.scan()
    assert resp["Count"] == 2


def test_write_event_with_float_duration_ms(sink):
    # float duration_ms/metadata values must convert to Decimal for DynamoDB
    event = make_event(duration_ms=12.5, metadata={"score": 0.987})
    sink.write([event])
    item = sink._table.get_item(Key={"id": event.id})["Item"]
    assert float(item["duration_ms"]) == 12.5
    assert float(item["metadata"]["score"]) == 0.987


def test_write_batch_over_25_items_is_sub_batched(sink):
    events = [make_event() for _ in range(60)]
    sink.write(events)
    resp = sink._table.scan()
    assert resp["Count"] == 60


def test_duplicate_delivery_is_not_a_duplicate_item(sink):
    event = make_event()
    sink.write([event])
    sink.write([event])  # simulated retry after crash between delivery and ack
    resp = sink._table.scan()
    assert resp["Count"] == 1


def test_ensure_indexes_is_idempotent(sink):
    sink.ensure_indexes()
    sink.ensure_indexes()


def test_ensure_indexes_raises_configuration_error_for_missing_table():
    from nosql_trace.errors import ConfigurationError

    config = Config(backend="dynamodb", dynamo_table_name="does-not-exist", dynamo_region="us-east-1")
    with mock_aws():
        missing_sink = DynamoSink(config)
        with pytest.raises(ConfigurationError):
            missing_sink.ensure_indexes()
