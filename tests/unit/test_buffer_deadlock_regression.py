import tempfile
import threading

from nosql_trace.buffer.sqlite_buffer import SQLiteBuffer
from nosql_trace.models import EventKind, LogEvent, utcnow


def test_push_150_events_does_not_deadlock():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        buf = SQLiteBuffer(f"{tmp}/buf_{{pid}}.db", max_buffer_bytes=1024)

        def do_pushes():
            for i in range(150):
                buf.push(LogEvent(id=f"evt-{i}", ts=utcnow(), kind=EventKind.CUSTOM, name="x"))

        t = threading.Thread(target=do_pushes, daemon=True)
        t.start()
        t.join(timeout=10)
        assert not t.is_alive(), "push() deadlocked (enforce_cap re-acquiring held lock)"
        buf.close()
