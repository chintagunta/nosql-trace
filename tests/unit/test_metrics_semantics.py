from nosql_trace._internal.metrics import Metrics


def test_metrics_semantics():
    m = Metrics()
    m.inc_queued(3)
    m.inc_flushed(1)
    m.inc_failed(2)
    m.inc_dropped(1)
    m.inc_retries(4)
    m.inc_index_failures(5)
    snap = m.snapshot()
    assert snap == {
        "queued": 3,
        "flushed": 1,
        "failed": 2,
        "dropped": 1,
        "retries": 4,
        "index_failures": 5,
    }


def test_logging_no_payload(caplog):
    import logging

    from nosql_trace.worker.flush_worker import FlushWorker
    from nosql_trace.buffer.sqlite_buffer import SQLiteBuffer
    from nosql_trace.config import Config
    from nosql_trace.errors import DeliveryError
    from nosql_trace.models import EventKind, LogEvent, utcnow

    class FailingSink:
        def write(self, events):
            raise DeliveryError("nope", transient=True)

        def ensure_indexes(self):
            pass

    import tempfile

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        buf = SQLiteBuffer(f"{tmp}/buf_{{pid}}.db", max_buffer_bytes=10 * 1024 * 1024)
        config = Config(backend="mongodb", mongo_uri="mongodb://localhost", db_name="d", backoff_base_s=0.01, backoff_max_s=0.01)
        worker = FlushWorker(buf, FailingSink(), config)
        event = LogEvent(id="abc", ts=utcnow(), kind=EventKind.CUSTOM, name="secret-payload-xyz")
        buf.push(event)
        with caplog.at_level(logging.WARNING, logger="nosql_trace"):
            worker._flush_once()
        assert any("secret-payload-xyz" not in r.message for r in caplog.records)
        assert not any("secret-payload-xyz" in r.message for r in caplog.records)
        buf.close()
