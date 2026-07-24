API reference
===============

``EventKind`` values: ``llm_call``, ``tool_call``, ``agent_step``,
``custom``. All functions below are identical regardless of ``backend``.

Configuration
---------------

.. autofunction:: nosql_trace.configure

Tracing & logging
--------------------

.. autofunction:: nosql_trace.trace
.. autofunction:: nosql_trace.log_event
.. autofunction:: nosql_trace.log_llm
.. autofunction:: nosql_trace.span
.. autofunction:: nosql_trace.traced
.. autofunction:: nosql_trace.flush

Operational health & replay
------------------------------

.. autofunction:: nosql_trace.trace_health
.. autofunction:: nosql_trace.replay
.. autofunction:: nosql_trace.replay_errors
.. autofunction:: nosql_trace.export_dead_letters

Reading traces back
----------------------

.. autofunction:: nosql_trace.get_trace
.. autofunction:: nosql_trace.list_traces

Models
--------

.. autoclass:: nosql_trace.EventKind
   :members:

.. autoclass:: nosql_trace.LogEvent
   :members:

.. autoclass:: nosql_trace.LLMUsage
   :members:

Full behavioral contracts:

- `specs/001-agentlog-mongo-sink/contracts/public-api.md <https://github.com/chintagunta/nosql-trace/blob/main/specs/001-agentlog-mongo-sink/contracts/public-api.md>`_ (original Mongo-only contract)
- `specs/002-multi-backend-sinks/contracts/public-api.md <https://github.com/chintagunta/nosql-trace/blob/main/specs/002-multi-backend-sinks/contracts/public-api.md>`_ (multi-backend additions)
- `specs/003-production-essentials/contracts/public-api.md <https://github.com/chintagunta/nosql-trace/blob/main/specs/003-production-essentials/contracts/public-api.md>`_ (identity fields, ``log_llm()``, health/replay, SDK auto-instrumentation)
- `specs/004-production-hardening/contracts/api.md <https://github.com/chintagunta/nosql-trace/blob/main/specs/004-production-hardening/contracts/api.md>`_ (concurrency/lifecycle fixes, write coalescing, sampling, redaction, OTel bridge, read API)
