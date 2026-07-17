from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable

from nosql_trace.errors import AgentLogError


class EventKind(str, Enum):
    LLM_CALL = "llm_call"
    TOOL_CALL = "tool_call"
    AGENT_STEP = "agent_step"
    CUSTOM = "custom"


_VALID_STATUS = ("ok", "error")


@dataclass
class LogEvent:
    id: str
    ts: datetime
    kind: EventKind
    name: str
    trace_id: str | None = None
    span_id: str | None = None
    parent_span_id: str | None = None
    input: dict[str, Any] | None = None
    output: dict[str, Any] | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    duration_ms: float | None = None
    status: str = "ok"
    error: str | None = None

    def __post_init__(self) -> None:
        if isinstance(self.kind, str) and not isinstance(self.kind, EventKind):
            try:
                self.kind = EventKind(self.kind)
            except ValueError:
                raise AgentLogError(f"invalid kind: {self.kind!r}") from None
        if not isinstance(self.kind, EventKind):
            raise AgentLogError(f"invalid kind: {self.kind!r}")
        if self.status not in _VALID_STATUS:
            raise AgentLogError(f"invalid status: {self.status!r}")
        if not self.name:
            raise AgentLogError("name must be non-empty")

    def to_mongo_doc(self) -> dict[str, Any]:
        doc = {
            "_id": self.id,
            "ts": self.ts,
            "kind": self.kind.value,
            "name": self.name,
            "trace_id": self.trace_id,
            "span_id": self.span_id,
            "parent_span_id": self.parent_span_id,
            "input": self.input,
            "output": self.output,
            "metadata": self.metadata,
            "duration_ms": self.duration_ms,
            "status": self.status,
            "error": self.error,
        }
        return doc


DropCallback = Callable[[LogEvent, str], None]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
