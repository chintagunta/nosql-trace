import mongomock
import pytest
from pymongo.errors import OperationFailure

from nosql_trace.config import Config
from nosql_trace.sink.mongo_sink import MongoSink


@pytest.fixture
def sink(monkeypatch):
    monkeypatch.setattr("nosql_trace.sink.mongo_sink.MongoClient", mongomock.MongoClient)
    config = Config(mongo_uri="mongodb://localhost/", db_name="testdb")
    s = MongoSink(config)
    yield s
    s.close()


def test_ensure_indexes_tolerates_unsupported_index_option(sink, monkeypatch):
    calls = []
    original_create_index = sink._collection.create_index

    def flaky_create_index(keys, **options):
        calls.append((keys, options))
        if len(calls) == 1:
            raise OperationFailure("unsupported index option on this flavor")
        return original_create_index(keys, **options)

    monkeypatch.setattr(sink._collection, "create_index", flaky_create_index)

    sink.ensure_indexes()  # must not raise

    assert sink._metrics.snapshot()["dropped"] == 1
    assert len(calls) == 3  # remaining indexes still attempted after first failed
