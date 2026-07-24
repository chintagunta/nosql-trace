import threading
import time

from nosql_trace._internal.metrics import Metrics
from nosql_trace.buffer.base import BufferBackend
from nosql_trace.config import Config
from nosql_trace.errors import DeliveryError
from nosql_trace.sink.base import SinkBackend

_CIRCUIT_BREAKER_THRESHOLD = 5
_CIRCUIT_BREAKER_COOLDOWN_S = 10.0


class FlushWorker:
    def __init__(self, buffer: BufferBackend, sink: SinkBackend, config: Config, metrics: Metrics | None = None):
        self._buffer = buffer
        self._sink = sink
        self._config = config
        self._metrics = metrics or Metrics()
        self._wake = threading.Event()
        self._stop_requested = threading.Event()
        self._thread: threading.Thread | None = None
        self._consecutive_failures = 0
        self._circuit_open_until = 0.0

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, daemon=True, name="nosql_trace-flush-worker")
        self._thread.start()

    def notify_size_threshold(self) -> None:
        self._wake.set()

    def _run(self) -> None:
        while not self._stop_requested.is_set():
            self._wake.wait(timeout=self._config.flush_interval_s)
            self._wake.clear()
            self._flush_once()

    def _flush_once(self) -> None:
        if time.time() < self._circuit_open_until:
            return
        limit = min(self._config.batch_size, getattr(self._sink, "max_batch_size", self._config.batch_size))
        batch = self._buffer.pop_batch(limit)
        if not batch:
            return
        seqs = [seq for seq, _ in batch]
        events = [event for _, event in batch]

        try:
            self._sink.write(events)
        except DeliveryError as exc:
            self._metrics.inc_failed(len(events))
            if exc.transient:
                self._handle_transient_failure(seqs, str(exc))
            else:
                self._handle_permanent_failure(seqs, str(exc))
            return
        except Exception as exc:  # unknown sink errors treated as transient, never raised to caller
            self._metrics.inc_failed(len(events))
            self._handle_transient_failure(seqs, str(exc))
            return

        self._consecutive_failures = 0
        self._buffer.ack(seqs)
        self._metrics.inc_flushed(len(events))

    def _handle_transient_failure(self, seqs: list[int], reason: str) -> None:
        self._consecutive_failures += 1
        backoff = min(
            self._config.backoff_base_s * (2 ** self._consecutive_failures),
            self._config.backoff_max_s,
        )
        if self._consecutive_failures >= _CIRCUIT_BREAKER_THRESHOLD:
            self._circuit_open_until = time.time() + _CIRCUIT_BREAKER_COOLDOWN_S
        self._buffer.requeue(seqs, error_reason=f"transient: {reason}", max_retries=self._config.max_retries)
        time.sleep(backoff)

    def _handle_permanent_failure(self, seqs: list[int], reason: str) -> None:
        if hasattr(self._buffer, "move_to_dead_letter"):
            self._buffer.move_to_dead_letter(seqs, error_reason=f"permanent: {reason}")
        else:
            self._buffer.ack(seqs)

    def flush_now(self) -> None:
        while self._buffer.size() > 0:
            before = self._buffer.size()
            self._flush_once()
            if self._buffer.size() >= before:
                break

    def stop(self, timeout: float = 10.0) -> None:
        self._stop_requested.set()
        self._wake.set()
        deadline = time.time() + timeout
        try:
            self.flush_now()
        except Exception:
            pass
        if self._thread is not None:
            self._thread.join(timeout=max(0.0, deadline - time.time()))
