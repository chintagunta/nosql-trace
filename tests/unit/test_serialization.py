import re

from nosql_trace.models import EventKind, LogEvent, utcnow
from nosql_trace.serialization import dumps_event, generate_ulid, loads_event

_ULID_RE = re.compile(r"^[0-9A-HJKMNP-TV-Z]{26}$")


def test_ulid_format():
    ulid = generate_ulid()
    assert len(ulid) == 26
    assert _ULID_RE.match(ulid)


def test_ulid_uniqueness():
    ulids = {generate_ulid() for _ in range(1000)}
    assert len(ulids) == 1000


def test_event_json_round_trip():
    event = LogEvent(
        id=generate_ulid(),
        ts=utcnow(),
        kind=EventKind.LLM_CALL,
        name="chat",
        input={"prompt": "hi"},
        output={"text": "hello"},
        metadata={"model": "x"},
        duration_ms=12.5,
    )
    payload = dumps_event(event)
    restored = loads_event(payload)
    assert restored.id == event.id
    assert restored.kind == event.kind
    assert restored.name == event.name
    assert restored.input == event.input
    assert restored.output == event.output
    assert restored.duration_ms == event.duration_ms
