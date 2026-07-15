from typing import Protocol

from nosqlsink.models import LogEvent


class SinkBackend(Protocol):
    def write(self, events: list[LogEvent]) -> None:
        """Raises nosqlsink.errors.DeliveryError(transient=...) on failure."""
        ...

    def ensure_indexes(self) -> None: ...
