from nosql_trace.models import EventKind, LLMUsage, LogEvent, utcnow
from nosql_trace.serialization import dumps_event, generate_ulid, loads_event, sanitize_event


def make_llm_event(**overrides):
    kwargs = dict(
        id=generate_ulid(),
        ts=utcnow(),
        kind=EventKind.LLM_CALL,
        name="gpt-5",
        llm_usage=LLMUsage(
            model="gpt-5",
            provider="openai",
            prompt_tokens=300,
            completion_tokens=400,
            total_tokens=700,
            latency=812.3,
            cost={"input": 0.001, "output": 0.004},
        ),
    )
    kwargs.update(overrides)
    return LogEvent(**kwargs)


def test_sanitize_truncates_output_but_not_llm_usage():
    event = make_llm_event(output={"text": "x" * 100_000})
    sanitized = sanitize_event(event, max_field_bytes=1024, max_doc_bytes=1024 * 1024)
    assert "_truncated_value" in sanitized.output
    assert sanitized.llm_usage.model == "gpt-5"
    assert sanitized.llm_usage.prompt_tokens == 300
    assert sanitized.llm_usage.cost == {"input": 0.001, "output": 0.004}


def test_sanitize_document_drop_clears_input_output_but_not_llm_usage():
    event = make_llm_event(input={"a": "y" * 5000}, output={"b": "z" * 5000})
    sanitized = sanitize_event(event, max_field_bytes=1024 * 1024, max_doc_bytes=200)
    assert sanitized.input is None
    assert sanitized.output is None
    assert sanitized.llm_usage.model == "gpt-5"
    assert sanitized.llm_usage.total_tokens == 700


def test_llm_usage_round_trips_through_serialization():
    event = make_llm_event()
    payload = dumps_event(event)
    reloaded = loads_event(payload)
    assert isinstance(reloaded.llm_usage, LLMUsage)
    assert reloaded.llm_usage == event.llm_usage


def test_event_without_llm_usage_round_trips_as_none():
    event = LogEvent(id=generate_ulid(), ts=utcnow(), kind=EventKind.TOOL_CALL, name="t")
    payload = dumps_event(event)
    reloaded = loads_event(payload)
    assert reloaded.llm_usage is None
