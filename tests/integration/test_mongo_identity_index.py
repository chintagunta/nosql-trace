import mongomock
import pytest

from nosql_trace.config import Config
from nosql_trace.sink.mongo_sink import MongoSink


@pytest.fixture
def sink(monkeypatch):
    monkeypatch.setattr("nosql_trace.sink.mongo_sink.MongoClient", mongomock.MongoClient)
    config = Config(mongo_uri="mongodb://localhost/", db_name="testdb")
    s = MongoSink(config)
    yield s
    s.close()


def test_ensure_indexes_creates_identity_compound_index(sink):
    sink.ensure_indexes()
    info = sink._collection.index_information()
    matching = [
        spec
        for spec in info.values()
        if [tuple(pair) for pair in spec["key"]] == [("tenant_id", 1), ("session_id", 1), ("ts", 1)]
    ]
    assert matching, f"no tenant_id/session_id/ts compound index found in {info}"


def test_ensure_indexes_identity_index_is_idempotent(sink):
    sink.ensure_indexes()
    sink.ensure_indexes()
    info = sink._collection.index_information()
    matching = [
        spec
        for spec in info.values()
        if [tuple(pair) for pair in spec["key"]] == [("tenant_id", 1), ("session_id", 1), ("ts", 1)]
    ]
    assert len(matching) == 1
