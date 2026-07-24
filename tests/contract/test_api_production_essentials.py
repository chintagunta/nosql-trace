import nosql_trace


def test_trace_identity_fields_stored_at_top_level(mongo_patch, tmp_path):
    nosql_trace.configure(
        mongo_uri="mongodb://localhost/",
        db_name="testdb",
        buffer_path=str(tmp_path / "buf_{pid}.db"),
        flush_interval_s=100,
    )
    with nosql_trace.trace(session_id="s-1", user_id="u-1", tenant_id="t-1", workflow_id="w-1"):
        event_id = nosql_trace.log_event("tool_call", "search")
    nosql_trace.flush(timeout=5.0)

    from nosql_trace.config import get_runtime

    doc = get_runtime().sink._collection.find_one({"_id": event_id})
    assert doc is not None
    assert doc["session_id"] == "s-1"
    assert doc["user_id"] == "u-1"
    assert doc["tenant_id"] == "t-1"
    assert doc["workflow_id"] == "w-1"
    assert "session_id" not in doc.get("metadata", {})


def test_trace_omitted_identity_fields_store_as_none(mongo_patch, tmp_path):
    nosql_trace.configure(
        mongo_uri="mongodb://localhost/",
        db_name="testdb",
        buffer_path=str(tmp_path / "buf_{pid}.db"),
        flush_interval_s=100,
    )
    event_id = nosql_trace.log_event("tool_call", "no-trace")
    nosql_trace.flush(timeout=5.0)

    from nosql_trace.config import get_runtime

    doc = get_runtime().sink._collection.find_one({"_id": event_id})
    assert doc is not None
    assert doc["tenant_id"] is None
    assert doc["session_id"] is None


def test_log_llm_stores_usage_and_truncates_oversized_output(mongo_patch, tmp_path):
    nosql_trace.configure(
        mongo_uri="mongodb://localhost/",
        db_name="testdb",
        buffer_path=str(tmp_path / "buf_{pid}.db"),
        flush_interval_s=100,
        max_field_bytes=1024,
    )
    huge_output = {"text": "x" * 100_000}
    event_id = nosql_trace.log_llm(
        model="gpt-5",
        provider="openai",
        prompt_tokens=300,
        completion_tokens=400,
        total_tokens=700,
        latency=812.3,
        cost={"input": 0.001, "output": 0.004},
        output=huge_output,
    )
    nosql_trace.flush(timeout=5.0)

    from nosql_trace.config import get_runtime

    doc = get_runtime().sink._collection.find_one({"_id": event_id})
    assert doc is not None
    assert "_truncated_value" in doc["output"]
    usage = doc["llm_usage"]
    assert usage["model"] == "gpt-5"
    assert usage["provider"] == "openai"
    assert usage["prompt_tokens"] == 300
    assert usage["completion_tokens"] == 400
    assert usage["total_tokens"] == 700
    assert usage["latency"] == 812.3
    assert usage["cost"] == {"input": 0.001, "output": 0.004}


def test_log_llm_without_optional_fields_stores_successfully(mongo_patch, tmp_path):
    nosql_trace.configure(
        mongo_uri="mongodb://localhost/",
        db_name="testdb",
        buffer_path=str(tmp_path / "buf_{pid}.db"),
        flush_interval_s=100,
    )
    event_id = nosql_trace.log_llm(model="gpt-5", provider="openai")
    nosql_trace.flush(timeout=5.0)

    from nosql_trace.config import get_runtime

    doc = get_runtime().sink._collection.find_one({"_id": event_id})
    assert doc is not None
    assert doc["llm_usage"]["model"] == "gpt-5"
    assert doc["llm_usage"]["cost"] is None
