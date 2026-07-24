import json
import os
import time
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any

from nosql_trace.models import EventKind, LLMUsage, LogEvent

_CROCKFORD_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def generate_ulid() -> str:
    """26-char Crockford-base32 ULID: 48-bit ms timestamp + 80 random bits.
    Not strictly monotonic within a millisecond — SQLite `seq` is the
    authoritative FIFO order, not this id (see research.md)."""
    ms = int(time.time() * 1000)
    rand = int.from_bytes(os.urandom(10), "big")
    value = (ms << 80) | rand
    chars = []
    for _ in range(26):
        chars.append(_CROCKFORD_ALPHABET[value & 0x1F])
        value >>= 5
    return "".join(reversed(chars))


def _json_default(obj: Any) -> Any:
    if isinstance(obj, datetime):
        return obj.isoformat()
    raise TypeError(f"not JSON serializable: {type(obj)!r}")


def dumps_event(event: LogEvent) -> bytes:
    return json.dumps(asdict(event), default=_json_default).encode("utf-8")


def loads_event(payload: bytes) -> LogEvent:
    data = json.loads(payload.decode("utf-8"))
    data["kind"] = EventKind(data["kind"])
    ts = data["ts"]
    data["ts"] = datetime.fromisoformat(ts) if isinstance(ts, str) else ts
    if data.get("llm_usage") is not None:
        data["llm_usage"] = LLMUsage(**data["llm_usage"])
    return LogEvent(**data)


def _field_bytes(value: dict | None) -> int:
    if value is None:
        return 0
    return len(json.dumps(value, default=_json_default).encode("utf-8"))


def sanitize_event(event: LogEvent, max_field_bytes: int, max_doc_bytes: int) -> LogEvent:
    """Enforces per-field and per-doc size guardrails in place, mutating
    and returning the same event. Runs before the event reaches the buffer
    (spec Section 3) so oversized payloads never bloat SQLite either.

    Caches the final dumps_event() payload as event._cached_payload so
    SQLiteBuffer.push() can reuse it instead of re-serializing the whole
    event a second time on the hot path (FR-011 p99 budget)."""
    for attr in ("input", "output"):
        value = getattr(event, attr)
        size = _field_bytes(value)
        if size > max_field_bytes:
            raw = json.dumps(value, default=_json_default)
            # Byte-slice + decode(errors="ignore"), not a character slice, so
            # a multibyte codepoint straddling the cut point is dropped
            # rather than corrupting the stored string (FR-008, research R7).
            truncated = raw.encode("utf-8")[:max_field_bytes].decode("utf-8", errors="ignore")
            setattr(event, attr, {"_truncated_value": truncated})
            event.metadata["_truncated"] = True
            event.metadata["_original_bytes"] = size

    payload = dumps_event(event)
    if len(payload) > max_doc_bytes:
        event.input = None
        event.output = None
        event.metadata["_dropped"] = True
        payload = dumps_event(event)

    event._cached_payload = payload
    return event
