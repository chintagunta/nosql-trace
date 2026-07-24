import tempfile

from nosql_trace.buffer.sqlite_buffer import SQLiteBuffer
from nosql_trace.config import Config
from nosql_trace.models import EventKind, LogEvent, utcnow
from nosql_trace.worker.flush_worker import FlushWorker


def _committed_row_count(buf) -> int:
    (count,) = buf._conn.execute("SELECT COUNT(*) FROM pending_logs").fetchone()
    return count


def test_push_is_memory_only_when_not_durable():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        buf = SQLiteBuffer(
            f"{tmp}/buf_{{pid}}.db",
            max_buffer_bytes=10 * 1024 * 1024,
            durable_push=False,
            commit_batch_size=200,
        )

        buf.push(LogEvent(id="e1", ts=utcnow(), kind=EventKind.CUSTOM, name="x"))
        assert _committed_row_count(buf) == 0, "push() must not commit on the caller thread when durable_push=False"
        assert buf.size() == 1, "size() must include staged (not-yet-committed) events"

        buf.drain_staged()
        assert _committed_row_count(buf) == 1
        assert buf.size() == 1
        buf.close()


def test_durable_push_true_commits_per_event():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        buf = SQLiteBuffer(f"{tmp}/buf_{{pid}}.db", max_buffer_bytes=10 * 1024 * 1024, durable_push=True)

        buf.push(LogEvent(id="e1", ts=utcnow(), kind=EventKind.CUSTOM, name="x"))
        assert _committed_row_count(buf) == 1
        assert buf.size() == 1
        buf.close()


def test_batch_size_threshold_triggers_drain():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        buf = SQLiteBuffer(
            f"{tmp}/buf_{{pid}}.db",
            max_buffer_bytes=10 * 1024 * 1024,
            durable_push=False,
            commit_batch_size=3,
        )
        notified = []
        buf.notify_size_threshold_cb = lambda: notified.append(1)
        for i in range(3):
            buf.push(LogEvent(id=f"e{i}", ts=utcnow(), kind=EventKind.CUSTOM, name="x"))
        assert notified, "reaching commit_batch_size must wake the worker to drain (push() itself stays memory-only)"
        assert _committed_row_count(buf) == 0, "push() must never commit inline, even at the threshold"
        buf.close()


def test_flush_now_drains_staged_first():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        buf = SQLiteBuffer(
            f"{tmp}/buf_{{pid}}.db",
            max_buffer_bytes=10 * 1024 * 1024,
            durable_push=False,
            commit_batch_size=200,
        )
        config = Config(
            backend="mongodb", mongo_uri="mongodb://localhost", db_name="d", durable_push=False
        )

        delivered = []

        class _RecordingSink:
            def write(self, events):
                delivered.extend(events)

            def ensure_indexes(self):
                pass

        worker = FlushWorker(buf, _RecordingSink(), config)
        buf.push(LogEvent(id="e1", ts=utcnow(), kind=EventKind.CUSTOM, name="x"))
        assert buf.size() == 1

        worker.flush_now()  # no worker thread started: drains inline
        assert len(delivered) == 1
        assert buf.size() == 0
        buf.close()
