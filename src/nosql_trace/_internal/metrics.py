import threading


class Metrics:
    """Local, in-process counters. Not exported to Mongo/anywhere; purely
    for optional debugging/observability of this instance."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.queued = 0
        self.flushed = 0
        self.failed = 0
        self.dropped = 0
        self.retries = 0
        self.index_failures = 0

    def inc_queued(self, n: int = 1) -> None:
        with self._lock:
            self.queued += n

    def inc_flushed(self, n: int = 1) -> None:
        with self._lock:
            self.flushed += n

    def inc_failed(self, n: int = 1) -> None:
        with self._lock:
            self.failed += n

    def inc_dropped(self, n: int = 1) -> None:
        with self._lock:
            self.dropped += n

    def inc_retries(self, n: int = 1) -> None:
        with self._lock:
            self.retries += n

    def inc_index_failures(self, n: int = 1) -> None:
        with self._lock:
            self.index_failures += n

    def snapshot(self) -> dict[str, int]:
        with self._lock:
            return {
                "queued": self.queued,
                "flushed": self.flushed,
                "failed": self.failed,
                "dropped": self.dropped,
                "retries": self.retries,
                "index_failures": self.index_failures,
            }
