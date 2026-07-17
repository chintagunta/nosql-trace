from typing import Protocol

from nosql_trace.models import LogEvent


class SinkBackend(Protocol):
    def write(self, events: list[LogEvent]) -> None:
        """Raises nosql_trace.errors.DeliveryError(transient=...) on failure."""
        ...

    def ensure_indexes(self) -> None: ...
