import pytest

from nosql_trace.errors import AgentLogError
from nosql_trace.models import EventKind, LogEvent, utcnow


def make_event(**overrides):
    kwargs = dict(
        id="01ABC",
        ts=utcnow(),
        kind=EventKind.TOOL_CALL,
        name="do_thing",
    )
    kwargs.update(overrides)
    return LogEvent(**kwargs)


def test_valid_event_constructs():
    event = make_event()
    assert event.status == "ok"
    assert event.metadata == {}


def test_string_kind_coerced_to_enum():
    event = make_event(kind="llm_call")
    assert event.kind is EventKind.LLM_CALL


def test_invalid_kind_raises():
    with pytest.raises(AgentLogError):
        make_event(kind="not_a_kind")


def test_invalid_status_raises():
    with pytest.raises(AgentLogError):
        make_event(status="bogus")


def test_empty_name_raises():
    with pytest.raises(AgentLogError):
        make_event(name="")


def test_to_mongo_doc_uses_id_as_underscore_id():
    event = make_event()
    doc = event.to_mongo_doc()
    assert doc["_id"] == "01ABC"
    assert "id" not in doc
