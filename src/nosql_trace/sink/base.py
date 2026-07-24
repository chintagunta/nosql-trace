from typing import Protocol

from nosql_trace.models import LogEvent


class SinkBackend(Protocol):
    def write(self, events: list[LogEvent]) -> None:
        """Raises nosql_trace.errors.DeliveryError(transient=...) on failure."""
        ...

    def ensure_indexes(self) -> None: ...

    def read_trace(self, trace_id: str) -> list[dict]:
        """Optional (FR-016): all events for a trace, ts-ascending."""
        ...

    def list_traces(
        self, *, tenant_id: str | None = None, session_id: str | None = None, limit: int = 100
    ) -> list[dict]:
        """Optional (FR-016): distinct recent trace summaries."""
        ...
