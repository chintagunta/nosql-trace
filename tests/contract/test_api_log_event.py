import nosql_trace


def test_log_event_reaches_mongo_after_flush(mongo_patch, tmp_path):
    nosql_trace.configure(
        mongo_uri="mongodb://localhost/",
        db_name="testdb",
        buffer_path=str(tmp_path / "buf_{pid}.db"),
        flush_interval_s=100,
    )
    event_id = nosql_trace.log_event("tool_call", "search", input={"q": "x"})
    nosql_trace.flush(timeout=5.0)

    from nosql_trace.config import get_runtime

    doc = get_runtime().sink._collection.find_one({"_id": event_id})
    assert doc is not None
    assert doc["name"] == "search"


def test_log_event_never_raises_on_delivery_failure(mongo_patch, tmp_path, monkeypatch):
    nosql_trace.configure(
        mongo_uri="mongodb://localhost/",
        db_name="testdb",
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
