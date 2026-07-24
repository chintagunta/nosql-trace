from nosql_trace.errors import DeliveryError


def test_uri_redaction():
    exc = DeliveryError("mongodb://user:pass@localhost:27017 failed", transient=True)
    assert "user:pass" not in str(exc)
    assert "mongodb://***@localhost:27017" in str(exc)


def test_redact_callback():
    import tempfile

    import nosql_trace as nt
    from nosql_trace.config import get_runtime

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        nt.configure(
            mongo_uri="mongodb://192.0.2.1:1",
            db_name="d",
            buffer_path=f"{tmp}/buf_{{pid}}.db",
            server_selection_timeout_ms=100,
            connect_timeout_ms=100,
            durable_push=True,
            redact_callback=lambda e: (setattr(e, "metadata", {"redacted": True}), e)[1],
        )
        nt.log_event("custom", "e1", metadata={"secret": "shh"})
        runtime = get_runtime()
        assert runtime.buffer.size() == 1
        batch = runtime.buffer.pop_batch(10)
        assert batch[0][1].metadata == {"redacted": True}


def test_redact_callback_returning_none_drops_event():
    import tempfile

    import nosql_trace as nt
    from nosql_trace.config import get_runtime

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        nt.configure(
            mongo_uri="mongodb://192.0.2.1:1",
            db_name="d",
            buffer_path=f"{tmp}/buf_{{pid}}.db",
            server_selection_timeout_ms=100,
            connect_timeout_ms=100,
            durable_push=True,
            redact_callback=lambda e: None,
        )
        nt.log_event("custom", "e1")
        runtime = get_runtime()
        assert runtime.buffer.size() == 0
