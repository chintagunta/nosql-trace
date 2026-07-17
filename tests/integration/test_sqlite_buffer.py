import os

from nosql_trace.buffer.sqlite_buffer import SQLiteBuffer
from nosql_trace.models import EventKind, LogEvent, utcnow
from nosql_trace.serialization import generate_ulid


def make_event():
    return LogEvent(id=generate_ulid(), ts=utcnow(), kind=EventKind.TOOL_CALL, name="t")


def test_push_and_pop_batch(tmp_path):
    buf = SQLiteBuffer(str(tmp_path / "buf_{pid}.db"), max_buffer_bytes=10**9)
    e1, e2 = make_event(), make_event()
    buf.push(e1)
    buf.push(e2)
    assert buf.size() == 2
    batch = buf.pop_batch(10)
    assert [ev.id for _, ev in batch] == [e1.id, e2.id]
    buf.close()


def test_ack_removes_rows(tmp_path):
    buf = SQLiteBuffer(str(tmp_path / "buf_{pid}.db"), max_buffer_bytes=10**9)
    buf.push(make_event())
    batch = buf.pop_batch(10)
    seqs = [seq for seq, _ in batch]
    buf.ack(seqs)
    assert buf.size() == 0
    buf.close()


def test_requeue_moves_to_dead_letter_after_max_retries(tmp_path):
    buf = SQLiteBuffer(str(tmp_path / "buf_{pid}.db"), max_buffer_bytes=10**9)
    buf.push(make_event())
    batch = buf.pop_batch(10)
    seqs = [seq for seq, _ in batch]
    for _ in range(3):
        buf.requeue(seqs, error_reason="boom", max_retries=3)
    assert buf.size() == 0
    (count,) = buf._conn.execute("SELECT COUNT(*) FROM dead_letter").fetchone()
    assert count == 1
    buf.close()


def test_crash_recovery_adopts_stale_process_file(tmp_path):
    import sqlite3
    import time as _time

    from nosql_trace.buffer.sqlite_buffer import _SCHEMA
    from nosql_trace.serialization import dumps_event

    pattern = str(tmp_path / "buf_{pid}.db")
    stale_path = pattern.format(pid="99999")

    conn = sqlite3.connect(stale_path)
    conn.executescript(_SCHEMA)
    event = make_event()
    conn.execute(
        "INSERT INTO pending_logs (id, payload, created_at) VALUES (?, ?, ?)",
        (event.id, dumps_event(event), _time.time()),
    )
    conn.commit()
    conn.close()

    new_buf = SQLiteBuffer(pattern, max_buffer_bytes=10**9)
    assert new_buf.size() >= 1
    assert not os.path.exists(stale_path)
    new_buf.close()
