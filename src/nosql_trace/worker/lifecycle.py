import atexit
import os
import signal
import threading

from nosql_trace.worker.flush_worker import FlushWorker

_registered_signals: set[int] = set()


def _make_handler(sig: int, worker: FlushWorker, previous):
    def handler(signum, frame):
        worker.stop()
        if callable(previous):
            previous(signum, frame)
        elif previous == signal.SIG_DFL:
            signal.signal(sig, signal.SIG_DFL)
            os.kill(os.getpid(), sig)
        # SIG_IGN or unrecognized: nothing further to do

    return handler


def register(worker: FlushWorker) -> None:
    atexit.register(worker.stop)
    if threading.current_thread() is not threading.main_thread():
        # signal.signal() only works from the main thread; atexit remains
        # the fallback for flush-on-exit in this case (research R2).
        return
    for sig in (signal.SIGTERM, signal.SIGINT):
        if sig not in _registered_signals:
            try:
                previous = signal.getsignal(sig)
                signal.signal(sig, _make_handler(sig, worker, previous))
                _registered_signals.add(sig)
            except (ValueError, OSError):
                # not in main thread, or signal unsupported on this platform
                pass
