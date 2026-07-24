import os
import sys
import tempfile
import time

import pytest

from nosql_trace.buffer.sqlite_buffer import SQLiteBuffer
from nosql_trace.models import EventKind, LogEvent, utcnow


def _make_event(i: int) -> LogEvent:
    return LogEvent(id=f"evt-{i}", ts=utcnow(), kind=EventKind.CUSTOM, name="x")


def test_live_sibling_pid_file_untouched():
    import subprocess
    import sys

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        pattern = f"{tmp}/buf_{{pid}}.db"

        # A genuinely separate, live process (not us) to own the sibling pid.
        sibling_proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            sibling_path = pattern.format(pid=sibling_proc.pid)

            import sqlite3

            conn = sqlite3.connect(sibling_path)
            conn.executescript(
                "CREATE TABLE IF NOT EXISTS pending_logs (seq INTEGER PRIMARY KEY, id TEXT, payload BLOB, "
                "created_at REAL, attempts INTEGER DEFAULT 0);"
            )
            conn.execute(
                "INSERT INTO pending_logs (id, payload, created_at, attempts) VALUES (?, ?, ?, 0)",
                ("evt-live", b"{}", time.time()),
            )
            conn.commit()
            conn.close()

            # Our own buffer (a distinct, our-own pid file) should not steal from the live sibling.
            buf = SQLiteBuffer(pattern, max_buffer_bytes=10 * 1024 * 1024)
            assert buf.size() == 0
            assert os.path.exists(sibling_path)
            buf.close()
        finally:
            sibling_proc.kill()
            sibling_proc.wait(timeout=5)


def test_dead_pid_pending_and_dead_letter_recovered():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        pattern = f"{tmp}/buf_{{pid}}.db"
        dead_pid = 999999  # exceedingly unlikely to be a live pid
        dead_path = pattern.format(pid=dead_pid)

        import sqlite3

        conn = sqlite3.connect(dead_path)
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS pending_logs (
                seq INTEGER PRIMARY KEY, id TEXT, payload BLOB, created_at REAL, attempts INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS dead_letter (
                seq INTEGER PRIMARY KEY, id TEXT, payload BLOB, created_at REAL,
                attempts INTEGER DEFAULT 0, error_reason TEXT
            );
            """
        )
        conn.execute(
            "INSERT INTO pending_logs (id, payload, created_at, attempts) VALUES (?, ?, ?, 0)",
            ("evt-dead-pending", b"{}", time.time()),
        )
        conn.execute(
            "INSERT INTO dead_letter (id, payload, created_at, attempts, error_reason) VALUES (?, ?, ?, 0, ?)",
            ("evt-dead-letter", b"{}", time.time(), "permanent: boom"),
        )
        conn.commit()
        conn.close()

        buf = SQLiteBuffer(pattern, max_buffer_bytes=10 * 1024 * 1024)
        assert buf.size() == 1
        assert buf.dead_letter_count() == 1
        assert not os.path.exists(dead_path)
        buf.close()


def test_unparseable_pid_file_only_claimed_when_old():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        pattern = f"{tmp}/buf_{{pid}}.db"
        weird_path = f"{tmp}/buf_notapid.db"

        import sqlite3

        conn = sqlite3.connect(weird_path)
        conn.executescript(
            "CREATE TABLE IF NOT EXISTS pending_logs (seq INTEGER PRIMARY KEY, id TEXT, payload BLOB, "
            "created_at REAL, attempts INTEGER DEFAULT 0);"
        )
        conn.execute(
            "INSERT INTO pending_logs (id, payload, created_at, attempts) VALUES (?, ?, ?, 0)",
            ("evt-fresh-unparseable", b"{}", time.time()),
        )
        conn.commit()
        conn.close()

        # Fresh mtime: must NOT be claimed yet.
        buf1 = SQLiteBuffer(pattern, max_buffer_bytes=10 * 1024 * 1024)
        assert buf1.size() == 0
        assert os.path.exists(weird_path)
        buf1.close()

        # Backdate mtime past 1h: now it should be claimed.
        old_time = time.time() - 3700
        os.utime(weird_path, (old_time, old_time))
        buf2 = SQLiteBuffer(pattern, max_buffer_bytes=10 * 1024 * 1024)
        assert buf2.size() == 1
        assert not os.path.exists(weird_path)
        buf2.close()


@pytest.mark.skipif(sys.platform == "win32", reason="os.fork() is POSIX-only")
def test_fork_reinit():
    import nosql_trace as nt
    from nosql_trace.config import get_runtime

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        nt.configure(
            mongo_uri="mongodb://192.0.2.1:1",
            db_name="d",
            buffer_path=f"{tmp}/buf_{{pid}}.db",
            server_selection_timeout_ms=100,
            connect_timeout_ms=100,
        )
        parent_runtime = get_runtime()
        parent_buffer_path = parent_runtime.buffer._path

        read_fd, write_fd = os.pipe()
        pid = os.fork()
        if pid == 0:
            os.close(read_fd)
            nt.log_event("custom", "child-event")
            child_path = get_runtime().buffer._path
            os.write(write_fd, child_path.encode())
            os.close(write_fd)
            os._exit(0)
        else:
            os.close(write_fd)
            os.waitpid(pid, 0)
            child_path = os.read(read_fd, 4096).decode()
            os.close(read_fd)

        assert child_path != parent_buffer_path
        assert str(pid) not in parent_buffer_path
        # Parent's own runtime/buffer untouched by the child's re-init.
        assert get_runtime().buffer._path == parent_buffer_path
