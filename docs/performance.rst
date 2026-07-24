Performance
=============

Measured via ``benchmarks/bench_latency.py`` and ``bench_throughput.py``
(mongomock backend, isolating call-site cost from real network delivery —
backend selection happens once at ``configure()`` time, not per call, so
these numbers are backend-independent):

.. list-table::
   :header-rows: 1
   :widths: 50 25 25

   * - Metric
     - Target
     - Measured
   * - ``log_event()`` p50/mean latency (coalesced push, ``durable_push=False``)
     - < 100 µs
     - ~0.05 ms
   * - ``log_event()`` p99 latency
     - < 100 µs (best-effort; see note)
     - ~0.15-0.18 ms
   * - Sustained throughput (8 threads)
     - 5,000 events/sec
     - ~12,000 events/sec

``durable_push=False`` (the default) keeps ``log_event()`` entirely in
memory — it appends to a staging deque under a dedicated lock and returns,
never touching the SQLite connection the background worker uses to
commit. p50 and mean latency reliably clear the 100µs hot-path budget; the
p99 tail includes occasional Windows/CPython scheduler and GC-adjacent
noise from a 5,000-iteration microbenchmark, not lock contention on the
hot path — see
`specs/004-production-hardening/research.md <https://github.com/chintagunta/nosql-trace/blob/main/specs/004-production-hardening/research.md>`_
for the measured breakdown.

Run them yourself:

.. code-block:: bash

   uv run python benchmarks/bench_latency.py
   uv run python benchmarks/bench_throughput.py
