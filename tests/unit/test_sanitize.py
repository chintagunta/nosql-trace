from nosql_trace.models import EventKind, LogEvent, utcnow
from nosql_trace.serialization import generate_ulid, sanitize_event


def make_event(**overrides):
    kwargs = dict(id=generate_ulid(), ts=utcnow(), kind=EventKind.TOOL_CALL, name="t")
    kwargs.update(overrides)
    return LogEvent(**kwargs)


def test_small_field_passes_through_unchanged():
    event = make_event(output={"data": "small"})
    sanitize_event(event, max_field_bytes=64 * 1024, max_doc_bytes=512 * 1024)
    assert event.output == {"data": "small"}
    assert "_truncated" not in event.metadata


def test_oversized_field_truncated():
    event = make_event(output={"data": "x" * 1000})
    sanitize_event(event, max_field_bytes=100, max_doc_bytes=512 * 1024)
    assert event.metadata["_truncated"] is True
    assert event.metadata["_original_bytes"] > 100


def test_oversized_doc_drops_input_output():
    event = make_event(input={"a": "y" * 5000}, output={"b": "z" * 5000})
    sanitize_event(event, max_field_bytes=64 * 1024, max_doc_bytes=200)
    assert event.input is None
    assert event.output is None
    assert event.metadata["_dropped"] is True
