import time

from nosql_trace.config import Config
from nosql_trace.errors import DeliveryError
from nosql_trace.models import EventKind, LogEvent, utcnow
from nosql_trace.serialization import generate_ulid
from nosql_trace.worker.flush_worker import FlushWorker


def make_event():
    return LogEvent(id=generate_ulid(), ts=utcnow(), kind=EventKind.TOOL_CALL, name="t")


class FakeBuffer:
    def __init__(self, events):
        self._rows = {i: e for i, e in enumerate(events)}
        self._next_seq = len(events)
        self.dead_letter = []

    def push(self, event):
        self._rows[self._next_seq] = event
        self._next_seq += 1

    def pop_batch(self, limit):
        items = list(self._rows.items())[:limit]
        return items

    def ack(self, seqs):
        for s in seqs:
            self._rows.pop(s, None)

    def requeue(self, seqs, error_reason=None, max_retries=8):
        pass

    def move_to_dead_letter(self, seqs, error_reason=""):
        for s in seqs:
            event = self._rows.pop(s, None)
            if event is not None:
                self.dead_letter.append(event)

    def size(self):
        return len(self._rows)

    def enforce_cap(self):
        pass


class FakeSinkAlwaysSucceeds:
    def __init__(self):
        self.written = []

    def write(self, events):
        self.written.extend(events)

    def ensure_indexes(self):
        pass


class FakeSinkTransientThenSucceeds:
    def __init__(self, fail_times):
        self.fail_times = fail_times
        self.calls = 0
        self.written = []

    def write(self, events):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise DeliveryError("temporary", transient=True)
        self.written.extend(events)

    def ensure_indexes(self):
        pass


class FakeSinkPermanentFailure:
    def write(self, events):
        raise DeliveryError("bad schema", transient=False)

    def ensure_indexes(self):
        pass


def make_config():
    return Config(
        mongo_uri="mongodb://x/",
        db_name="d",
        batch_size=10,
        flush_interval_s=100,
        backoff_base_s=0.01,
        backoff_max_s=0.02,
        max_retries=8,
    )


def test_success_path_acks_and_flushes():
    events = [make_event()]
    buf = FakeBuffer(events)
    sink = FakeSinkAlwaysSucceeds()
    worker = FlushWorker(buf, sink, make_config())
    worker._flush_once()
    assert buf.size() == 0
    assert len(sink.written) == 1


def test_transient_failure_requeues_and_eventually_succeeds():
    events = [make_event()]
    buf = FakeBuffer(events)
    sink = FakeSinkTransientThenSucceeds(fail_times=1)
    worker = FlushWorker(buf, sink, make_config())
    worker._flush_once()  # fails, requeues (no-op pop for FakeBuffer keeps row)
    assert buf.size() == 1
    worker._flush_once()  # succeeds
    assert buf.size() == 0
    assert len(sink.written) == 1


def test_permanent_failure_moves_to_dead_letter_without_retry():
    events = [make_event()]
    buf = FakeBuffer(events)
    sink = FakeSinkPermanentFailure()
    worker = FlushWorker(buf, sink, make_config())
    worker._flush_once()
    assert buf.size() == 0
    assert len(buf.dead_letter) == 1


def test_circuit_breaker_opens_after_consecutive_failures():
    events = [make_event()]
    buf = FakeBuffer(events)
    sink = FakeSinkTransientThenSucceeds(fail_times=1000)
    worker = FlushWorker(buf, sink, make_config())
    for _ in range(5):
        worker._flush_once()
    assert worker._circuit_open_until > time.time()
