import mongomock
import pytest

from nosql_trace.config import Config
from nosql_trace.models import EventKind, LogEvent, utcnow
from nosql_trace.serialization import generate_ulid
from nosql_trace.sink.mongo_sink import MongoSink


@pytest.fixture
def sink(monkeypatch):
    monkeypatch.setattr("nosql_trace.sink.mongo_sink.MongoClient", mongomock.MongoClient)
    config = Config(mongo_uri="mongodb://localhost/", db_name="testdb")
    s = MongoSink(config)
    yield s
    s.close()


def make_event():
    return LogEvent(id=generate_ulid(), ts=utcnow(), kind=EventKind.TOOL_CALL, name="t")


def test_write_inserts_batch(sink):
    events = [make_event(), make_event()]
    sink.write(events)
    assert sink._collection.count_documents({}) == 2


def test_write_empty_is_noop(sink):
    sink.write([])
    assert sink._collection.count_documents({}) == 0


def test_duplicate_id_on_retry_is_treated_as_success(sink):
    event = make_event()
    sink.write([event])
    # Simulate a retry after a crash between delivery and local ack.
    sink.write([event])
    assert sink._collection.count_documents({}) == 1


def test_ensure_indexes_is_idempotent(sink):
    sink.ensure_indexes()
    sink.ensure_indexes()
    names = set(sink._collection.index_information().keys())
    assert any("trace_id" in n for n in names)
