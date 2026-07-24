import tempfile
import threading
import time

from nosql_trace.buffer.sqlite_buffer import SQLiteBuffer
from nosql_trace.config import Config
from nosql_trace.errors import DeliveryError
from nosql_trace.models import EventKind, LogEvent, utcnow
from nosql_trace.worker.flush_worker import FlushWorker


class _AlwaysFailingSink:
    def write(self, events):
        raise DeliveryError("always fails", transient=True)

    def ensure_indexes(self):
        pass


def test_flush_now_returns_within_timeout_no_caller_backoff_sleep():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        buf = SQLiteBuffer(f"{tmp}/buf_{{pid}}.db", max_buffer_bytes=10 * 1024 * 1024)
        config = Config(
            backend="mongodb",
            mongo_uri="mongodb://localhost",
            db_name="d",
            backoff_base_s=5.0,
            backoff_max_s=60.0,
            flush_interval_s=30.0,
        )
        worker = FlushWorker(buf, _AlwaysFailingSink(), config)
        worker.start()
        buf.push(LogEvent(id="e1", ts=utcnow(), kind=EventKind.CUSTOM, name="x"))

        start = time.perf_counter()
        worker.flush_now(timeout=2.0)
        elapsed = time.perf_counter() - start

        assert elapsed <= 3.0, f"flush_now blocked caller thread for {elapsed}s (backoff sleep leaked in)"
        worker.stop(timeout=1.0)
        buf.close()


def test_size_threshold_wakes_worker_before_flush_interval():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        buf = SQLiteBuffer(f"{tmp}/buf_{{pid}}.db", max_buffer_bytes=10 * 1024 * 1024)
        config = Config(
            backend="mongodb",
            mongo_uri="mongodb://localhost",
            db_name="d",
            batch_size=3,
            flush_interval_s=30.0,
        )

        flushed = threading.Event()

        class _RecordingSink:
            def write(self, events):
                flushed.set()

            def ensure_indexes(self):
                pass

        worker = FlushWorker(buf, _RecordingSink(), config)
        buf.notify_size_threshold_cb = worker.notify_size_threshold
        buf.size_threshold = config.batch_size
        worker.start()

        for i in range(3):
            buf.push(LogEvent(id=f"e{i}", ts=utcnow(), kind=EventKind.CUSTOM, name="x"))

        assert flushed.wait(timeout=5.0), "worker was not woken by size threshold before flush_interval_s"
        worker.stop(timeout=1.0)
        buf.close()
