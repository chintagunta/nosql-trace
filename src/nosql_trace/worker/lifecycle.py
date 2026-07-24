import atexit
import signal

from nosql_trace.worker.flush_worker import FlushWorker

_registered_signals: set[int] = set()


def register(worker: FlushWorker) -> None:
    atexit.register(worker.stop)
    for sig in (signal.SIGTERM, signal.SIGINT):
        if sig not in _registered_signals:
            try:
                signal.signal(sig, lambda *_: worker.stop())
                _registered_signals.add(sig)
            except (ValueError, OSError):
                # not in main thread, or signal unsupported on this platform
                pass
