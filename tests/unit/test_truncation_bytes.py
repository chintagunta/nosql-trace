from nosql_trace.models import EventKind, LogEvent, utcnow
from nosql_trace.serialization import sanitize_event


def test_multibyte_truncation_never_exceeds_budget_and_decodes_cleanly():
    # Each "\U0001F600" emoji is 4 bytes in UTF-8; a naive char-slice would
    # split a multibyte codepoint in half, either overshooting the byte
    # budget or corrupting the string on decode (FR-008).
    big_value = {"text": "\U0001F600" * 5000}
    event = LogEvent(id="e1", ts=utcnow(), kind=EventKind.CUSTOM, name="x", input=big_value)

    sanitized = sanitize_event(event, max_field_bytes=101, max_doc_bytes=10 * 1024 * 1024)

    truncated = sanitized.input["_truncated_value"]
    encoded = truncated.encode("utf-8", errors="strict")  # raises if a codepoint was split
    assert len(encoded) <= 101
