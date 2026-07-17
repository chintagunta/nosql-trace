import nosql_trace


def test_oversized_output_never_raises_and_is_marked(mongo_patch, tmp_path):
    nosql_trace.configure(
        mongo_uri="mongodb://localhost/",
        db_name="testdb",
        buffer_path=str(tmp_path / "buf_{pid}.db"),
        flush_interval_s=100,
        max_field_bytes=1024,
        max_doc_bytes=4096,
    )
    event_id = nosql_trace.log_event("tool_call", "big_result", output={"data": "x" * 2_000_000})
    nosql_trace.flush(timeout=5.0)

    from nosql_trace.config import get_runtime

    doc = get_runtime().sink._collection.find_one({"_id": event_id})
    assert doc is not None
    assert doc["metadata"].get("_truncated") or doc["metadata"].get("_dropped")
