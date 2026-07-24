import boto3
import mongomock
import pytest
from moto import mock_aws

from nosql_trace.config import Config
from nosql_trace.models import EventKind, LogEvent, utcnow
from nosql_trace.serialization import generate_ulid
from nosql_trace.sink.dynamo_sink import DynamoSink
from nosql_trace.sink.mongo_sink import MongoSink

MONGO_TABLE = "reads-test"
DYNAMO_TABLE = "agentlogs-read-test"


def make_event(**overrides):
    kwargs = dict(id=generate_ulid(), ts=utcnow(), kind=EventKind.TOOL_CALL, name="t")
    kwargs.update(overrides)
    return LogEvent(**kwargs)


@pytest.fixture
def mongo_sink(monkeypatch):
    import nosql_trace.sink.mongo_sink as mongo_sink_module

    monkeypatch.setattr(mongo_sink_module, "MongoClient", mongomock.MongoClient)
    config = Config(backend="mongodb", mongo_uri="mongodb://localhost/", db_name="d", collection_name=MONGO_TABLE)
    sink = MongoSink(config)
    yield sink
    sink.close()


def test_mongo_get_trace_returns_ts_ascending(mongo_sink):
    from datetime import timedelta

    earlier = utcnow()
    later = earlier + timedelta(seconds=1)
    e1 = make_event(trace_id="t1", ts=earlier)
    e2 = make_event(trace_id="t1", ts=later)
    e_other = make_event(trace_id="t2")
    mongo_sink.write([e2, e1, e_other])  # written out of order

    events = mongo_sink.read_trace("t1")
    assert len(events) == 2
    assert [e["id"] for e in events] == [e1.id, e2.id]
    tss = [e["ts"] for e in events]
    assert tss == sorted(tss)


def test_mongo_list_traces_filters_by_tenant(mongo_sink):
    mongo_sink.write([make_event(trace_id="t1", tenant_id="acme")])
    mongo_sink.write([make_event(trace_id="t2", tenant_id="other")])

    results = mongo_sink.list_traces(tenant_id="acme")
    trace_ids = {r["trace_id"] for r in results}
    assert trace_ids == {"t1"}


@pytest.fixture
def dynamo_sink():
    with mock_aws():
        client = boto3.client("dynamodb", region_name="us-east-1")
        client.create_table(
            TableName=DYNAMO_TABLE,
            KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        config = Config(backend="dynamodb", dynamo_table_name=DYNAMO_TABLE, dynamo_region="us-east-1")
        sink = DynamoSink(config)
        yield sink
        sink.close()


def test_dynamo_list_traces_queries_gsi_after_ensure_indexes(dynamo_sink):
    dynamo_sink.ensure_indexes()
    dynamo_sink.write([make_event(trace_id="t1", tenant_id="acme", session_id="s1")])
    dynamo_sink.write([make_event(trace_id="t2", tenant_id="other", session_id="s2")])

    results = dynamo_sink.list_traces(tenant_id="acme", session_id="s1")
    trace_ids = {r["trace_id"] for r in results}
    assert trace_ids == {"t1"}


def test_unconfigured_get_trace_and_list_traces_return_empty(monkeypatch):
    from nosql_trace.config import get_runtime

    monkeypatch.setattr(get_runtime(), "sink", None)
    import nosql_trace as nt

    assert nt.get_trace("whatever") == []
    assert nt.list_traces() == []
