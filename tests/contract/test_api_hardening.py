import os
import tempfile

from nosql_trace.buffer.sqlite_buffer import SQLiteBuffer
from nosql_trace.config import Config
from nosql_trace.errors import DeliveryError
from nosql_trace.models import EventKind, LogEvent, utcnow
from nosql_trace.worker.flush_worker import FlushWorker


class _TransientFailingSink:
    def write(self, events):
        raise DeliveryError("transient boom", transient=True)

    def ensure_indexes(self):
        pass


class _PermanentFailingSink:
    def write(self, events):
        raise DeliveryError("permanent boom", transient=False)

    def ensure_indexes(self):
        pass


def _config(**overrides):
    return Config(backend="mongodb", mongo_uri="mongodb://localhost", db_name="d", **overrides)


def test_buffer_size_bytes_matches_file_size():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        buf = SQLiteBuffer(f"{tmp}/buf_{{pid}}.db", max_buffer_bytes=10 * 1024 * 1024, durable_push=True)
        buf.push(LogEvent(id="e1", ts=utcnow(), kind=EventKind.CUSTOM, name="x"))

        assert buf.file_size_bytes() == os.path.getsize(buf._path)
        buf.close()


def test_retries_increments_independent_of_failed():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        buf = SQLiteBuffer(f"{tmp}/buf_{{pid}}.db", max_buffer_bytes=10 * 1024 * 1024, durable_push=True)
        worker = FlushWorker(buf, _PermanentFailingSink(), _config(backoff_base_s=0.01, backoff_max_s=0.01))
        buf.push(LogEvent(id="e1", ts=utcnow(), kind=EventKind.CUSTOM, name="x"))

        worker._flush_once()
        snap = worker._metrics.snapshot()
        assert snap["failed"] == 1
        assert snap["retries"] == 0, "a permanent failure must not increment retries (only transient does)"
        buf.close()


def test_retries_increments_on_transient_requeue():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        buf = SQLiteBuffer(f"{tmp}/buf_{{pid}}.db", max_buffer_bytes=10 * 1024 * 1024, durable_push=True)
        worker = FlushWorker(buf, _TransientFailingSink(), _config(backoff_base_s=0.01, backoff_max_s=0.01))
        buf.push(LogEvent(id="e1", ts=utcnow(), kind=EventKind.CUSTOM, name="x"))

        worker._flush_once()
        snap = worker._metrics.snapshot()
        assert snap["failed"] == 1
        assert snap["retries"] == 1
        buf.close()
