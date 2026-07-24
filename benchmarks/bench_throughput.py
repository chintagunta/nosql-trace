"""Simulate N concurrent 'agent' threads emitting events for T seconds each;
measure sustained events/sec the buffer absorbs. Uses mongomock so the
result isolates buffer/call-site throughput from real network delivery.
"""

import tempfile
import threading
import time

import mongomock

import nosql_trace

N_THREADS = 8
DURATION_S = 3.0


def worker(stop_at: float, counter: list[int], lock: threading.Lock) -> None:
    local_count = 0
    while time.time() < stop_at:
        nosql_trace.log_event("tool_call", "bench", input={"i": local_count})
        local_count += 1
    with lock:
        counter[0] += local_count


def main() -> None:
    import nosql_trace.sink.mongo_sink as mongo_sink_module

    mongo_sink_module.MongoClient = mongomock.MongoClient

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        nosql_trace.configure(
            mongo_uri="mongodb://localhost/",
            db_name="bench",
            buffer_path=f"{tmp}/buf_{{pid}}.db",
            flush_interval_s=3600,
        )
        counter = [0]
        lock = threading.Lock()
        stop_at = time.time() + DURATION_S
        threads = [
            threading.Thread(target=worker, args=(stop_at, counter, lock)) for _ in range(N_THREADS)
        ]
        start = time.time()
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        elapsed = time.time() - start

        total = counter[0]
        print(f"threads={N_THREADS} duration={elapsed:.2f}s total_events={total}")
        print(f"sustained throughput: {total / elapsed:.0f} events/sec")


if __name__ == "__main__":
    main()
