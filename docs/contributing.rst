Contributing
==============

.. code-block:: bash

   uv sync --dev

   # fast tests, no I/O beyond SQLite tmp files
   uv run pytest tests/unit tests/contract

   # SQLite + mongomock/moto (in-process fakes) by default
   uv run pytest tests/integration

   # opt in to a real MongoDB instance
   MONGO_TEST_URI="mongodb://localhost:27017" uv run pytest tests/integration

   # opt in to real AWS DynamoDB
   DYNAMO_TEST_TABLE="agentlogs-it" AWS_REGION="us-east-1" uv run pytest tests/integration/test_dynamo_sink.py

Benchmarks
------------

.. code-block:: bash

   uv run python benchmarks/bench_latency.py
   uv run python benchmarks/bench_throughput.py

Project layout
----------------

.. code-block:: text

   src/nosql_trace/
   ├── __init__.py       # public API re-exports
   ├── api.py             # log_event(), span(), traced(), trace(), log_llm(), flush(),
   │                       #   trace_health(), replay(), replay_errors(), export_dead_letters(),
   │                       #   get_trace(), list_traces()
   ├── config.py           # Config dataclass, backend selection, configure()
   ├── models.py            # LogEvent, EventKind, LLMUsage
   ├── context.py            # contextvars for trace_id/span stack/identity fields
   ├── serialization.py       # ULID generation, JSON encode/decode, size guardrails
   ├── errors.py               # exception types
   ├── buffer/                  # BufferBackend protocol + SQLite (WAL) implementation
   ├── sink/                     # SinkBackend protocol + MongoDB + DynamoDB implementations
   ├── worker/                    # background flush thread + lifecycle hooks
   ├── _internal/                  # metrics counters + OpenTelemetry soft-import bridge
   └── integrations/                 # opt-in SDK auto-instrumentation (openai, anthropic,
                                       #   langchain, crewai, agno, llamaindex, pydanticai);
                                       #   never imported by __init__.py

   tests/{unit,integration,contract}/
   benchmarks/{bench_latency,bench_throughput}.py

Building these docs
----------------------

.. code-block:: bash

   uv sync --group docs
   uv run sphinx-build -b html docs docs/_build/html

Starting a new feature
-------------------------

This repository uses a spec-first workflow: every feature gets its own
``specs/NNN-feature-name/`` directory (``spec.md``, ``plan.md``,
``research.md``, ``data-model.md``, ``contracts/``, ``quickstart.md``,
``tasks.md``), driven by the ``/speckit-specify`` → ``/speckit-plan`` →
``/speckit-tasks`` → ``/speckit-implement`` command sequence. Project-wide
principles (test-first, library-first, simplicity) are recorded in
``.specify/memory/constitution.md`` — read it before proposing a design
that departs from prior features' conventions.

Design docs
-------------

- `specs/001-agentlog-mongo-sink/ <https://github.com/chintagunta/nosql-trace/tree/main/specs/001-agentlog-mongo-sink>`_ — original durable MongoDB sink
- `specs/002-multi-backend-sinks/ <https://github.com/chintagunta/nosql-trace/tree/main/specs/002-multi-backend-sinks>`_ — DynamoDB + Mongo-flavor compatibility extension
- `specs/003-production-essentials/ <https://github.com/chintagunta/nosql-trace/tree/main/specs/003-production-essentials>`_ — identity fields, cost tracking, health/replay, SDK auto-instrumentation
- `specs/004-production-hardening/ <https://github.com/chintagunta/nosql-trace/tree/main/specs/004-production-hardening>`_ — concurrency/lifecycle fixes, write coalescing, sampling, redaction, OTel bridge, read API
- `specs/005-sphinx-docs/ <https://github.com/chintagunta/nosql-trace/tree/main/specs/005-sphinx-docs>`_ — this documentation site
