"""Measure log_event() call-site latency (p50/p95/p99), isolating
serialization cost from SQLite insert cost. Uses mongomock so no live
Mongo is required; the flush worker's own delivery cost is irrelevant to
this benchmark since log_event() never waits on it.
"""

import statistics
import tempfile
import time

import mongomock

import nosql_trace
from nosql_trace.models import EventKind, LogEvent, utcnow
from nosql_trace.serialization import dumps_event, generate_ulid

N = 5000


def percentile(values: list[float], p: float) -> float:
    values = sorted(values)
    idx = min(len(values) - 1, int(len(values) * p))
    return values[idx]


def bench_serialization_only() -> list[float]:
    latencies = []
    for _ in range(N):
        event = LogEvent(id=generate_ulid(), ts=utcnow(), kind=EventKind.TOOL_CALL, name="bench")
        start = time.perf_counter()
        dumps_event(event)
        latencies.append((time.perf_counter() - start) * 1000)
    return latencies


def bench_log_event_call_site() -> list[float]:
    import nosql_trace.sink.mongo_sink as mongo_sink_module

    mongo_sink_module.MongoClient = mongomock.MongoClient

    with tempfile.TemporaryDirectory() as tmp:
        nosql_trace.configure(
            mongo_uri="mongodb://localhost/",
            db_name="bench",
            buffer_path=f"{tmp}/buf_{{pid}}.db",
            flush_interval_s=3600,
        )
        latencies = []
        for _ in range(N):
            start = time.perf_counter()
            nosql_trace.log_event("tool_call", "bench", input={"i": 1})
            latencies.append((time.perf_counter() - start) * 1000)
        return latencies


def report(name: str, latencies: list[float]) -> None:
    print(f"\n{name} (n={len(latencies)})")
    print(f"  p50: {percentile(latencies, 0.50):.4f} ms")
    print(f"  p95: {percentile(latencies, 0.95):.4f} ms")
    print(f"  p99: {percentile(latencies, 0.99):.4f} ms")
    print(f"  mean: {statistics.mean(latencies):.4f} ms")


if __name__ == "__main__":
    report("serialization only (dumps_event)", bench_serialization_only())
    report("log_event() call-site (serialize + SQLite insert)", bench_log_event_call_site())
