import time

from nosql_trace.buffer.sqlite_buffer import SQLiteBuffer
from nosql_trace.models import EventKind, LogEvent, utcnow
from nosql_trace.serialization import generate_ulid


def make_event():
    return LogEvent(id=generate_ulid(), ts=utcnow(), kind=EventKind.TOOL_CALL, name="t")


def test_oldest_pending_age_s_is_none_when_empty(tmp_path):
    buf = SQLiteBuffer(str(tmp_path / "buf_{pid}.db"), max_buffer_bytes=10**9)
    assert buf.oldest_pending_age_s() is None
    buf.close()


def test_oldest_pending_age_s_reflects_oldest_row(tmp_path):
    buf = SQLiteBuffer(str(tmp_path / "buf_{pid}.db"), max_buffer_bytes=10**9)
    buf.push(make_event())
    time.sleep(0.05)
    age = buf.oldest_pending_age_s()
    assert age is not None
    assert age >= 0.04
    buf.close()


def test_dead_letter_snapshot_returns_without_deleting(tmp_path):
    buf = SQLiteBuffer(str(tmp_path / "buf_{pid}.db"), max_buffer_bytes=10**9)
    event = make_event()
    buf.push(event)
    batch = buf.pop_batch(10)
    seqs = [s for s, _ in batch]
    buf.move_to_dead_letter(seqs, error_reason="permanent: bad schema")

    snapshot = buf.dead_letter_snapshot()
    assert len(snapshot) == 1
    assert snapshot[0]["id"] == event.id
    assert snapshot[0]["error_reason"] == "permanent: bad schema"

    # confirm nothing was removed
    assert buf.dead_letter_snapshot() == snapshot
    buf.close()
