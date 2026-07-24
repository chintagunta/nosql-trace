import mongomock
import pytest

import nosql_trace
from nosql_trace.errors import DeliveryError


@pytest.fixture
def configured(monkeypatch, tmp_path):
    monkeypatch.setattr("nosql_trace.sink.mongo_sink.MongoClient", mongomock.MongoClient)
    nosql_trace.configure(
        mongo_uri="mongodb://localhost/",
        db_name="testdb",
        buffer_path=str(tmp_path / "buf_{pid}.db"),
        flush_interval_s=100,
        max_retries=2,
        backoff_base_s=0.001,
        backoff_max_s=0.005,
    )
    yield
    import nosql_trace.config as config_module

    if config_module._runtime.worker is not None:
        config_module._runtime.worker.stop()
    config_module._runtime.config = None
    config_module._runtime.buffer = None
    config_module._runtime.sink = None
    config_module._runtime.worker = None


def test_trace_health_and_export_reflect_dead_lettered_event(configured, monkeypatch):
    from nosql_trace.config import get_runtime

    def always_permanent(events):
        raise DeliveryError("bad schema", transient=False)

    monkeypatch.setattr(get_runtime().sink, "write", always_permanent)
    event_id = nosql_trace.log_event("tool_call", "will-fail")
    nosql_trace.flush(timeout=2.0)

    health = nosql_trace.trace_health()
    assert health["dead_lettered"] == 1
    assert health["failed"] >= 1

    records = nosql_trace.export_dead_letters()
    assert len(records) == 1
    assert records[0]["id"] == event_id
    assert "bad schema" in records[0]["error_reason"]

    # export must not remove records
    assert nosql_trace.export_dead_letters() == records


def test_replay_redelivers_dead_lettered_event_exactly_once(configured, monkeypatch):
    from nosql_trace.config import get_runtime

    call_count = {"n": 0}
    real_write = get_runtime().sink.write

    def flaky_then_ok(events):
        call_count["n"] += 1
        raise DeliveryError("bad schema", transient=False)

    monkeypatch.setattr(get_runtime().sink, "write", flaky_then_ok)
    event_id = nosql_trace.log_event("tool_call", "will-fail")
    nosql_trace.flush(timeout=2.0)
    assert nosql_trace.trace_health()["dead_lettered"] == 1

    monkeypatch.setattr(get_runtime().sink, "write", real_write)
    replayed = nosql_trace.replay()

    assert replayed == 1
    assert nosql_trace.trace_health()["dead_lettered"] == 0
    doc = get_runtime().sink._collection.find_one({"_id": event_id})
    assert doc is not None


def test_replay_errors_only_replays_permanent_classified_events(configured, monkeypatch):
    from nosql_trace.config import get_runtime

    def always_permanent(events):
        raise DeliveryError("validation failure", transient=False)

    monkeypatch.setattr(get_runtime().sink, "write", always_permanent)
    permanent_id = nosql_trace.log_event("tool_call", "permanent-fail")
    nosql_trace.flush(timeout=2.0)

    def always_transient(events):
        raise DeliveryError("network blip", transient=True)

    monkeypatch.setattr(get_runtime().sink, "write", always_transient)
    transient_id = nosql_trace.log_event("tool_call", "transient-fail")
    # exhaust retries so it dead-letters too
    for _ in range(5):
        nosql_trace.flush(timeout=2.0)

    assert nosql_trace.trace_health()["dead_lettered"] == 2

    real_write = get_runtime().sink.write

    def guarded_write(events):
        assert all(e.id != transient_id for e in events), (
            "replay_errors() must not replay transient-exhausted events"
        )
        return real_write(events)

    monkeypatch.setattr(get_runtime().sink, "write", guarded_write)
    replayed = nosql_trace.replay_errors()
    assert replayed == 1

    records = [r["id"] for r in nosql_trace.export_dead_letters()]
    assert transient_id in records
    assert permanent_id not in records
