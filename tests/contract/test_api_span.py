import pytest

import nosql_trace


def test_nested_span_links_parent_and_trace(mongo_patch, tmp_path):
    nosql_trace.configure(
        mongo_uri="mongodb://localhost/",
        db_name="testdb",
        buffer_path=str(tmp_path / "buf_{pid}.db"),
        flush_interval_s=100,
    )
    with nosql_trace.span("outer") as outer_span_id:
        nosql_trace.log_event("tool_call", "inner_call")

    nosql_trace.flush(timeout=5.0)

    from nosql_trace.config import get_runtime

    docs = list(get_runtime().sink._collection.find({}))
    outer_doc = next(d for d in docs if d["name"] == "outer")
    inner_doc = next(d for d in docs if d["name"] == "inner_call")

    assert outer_doc["span_id"] == outer_span_id
    assert inner_doc["parent_span_id"] == outer_span_id
    assert inner_doc["trace_id"] == outer_doc["trace_id"]


def test_exception_inside_span_recorded_as_error_and_reraised(mongo_patch, tmp_path):
    nosql_trace.configure(
        mongo_uri="mongodb://localhost/",
        db_name="testdb",
        buffer_path=str(tmp_path / "buf_{pid}.db"),
        flush_interval_s=100,
    )
    with pytest.raises(ValueError):
        with nosql_trace.span("risky"):
            raise ValueError("boom")

    nosql_trace.flush(timeout=5.0)

    from nosql_trace.config import get_runtime

    doc = get_runtime().sink._collection.find_one({"name": "risky"})
    assert doc["status"] == "error"
    assert "boom" in doc["error"]
