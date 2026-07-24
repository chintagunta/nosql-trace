Quickstart
==========

**Durable, pluggable NoSQL log sink for agentic workflows.** Embed it in an
agent process to record LLM calls, tool calls, and agent steps that survive
process crashes, never block your agent on network I/O, and never raise
into your application code — regardless of which backend you send them to.

Supported backends:

- **MongoDB** (and MongoDB-API-compatible flavors: Amazon DocumentDB, Azure
  Cosmos DB's Mongo API, FerretDB — via ``mongo_uri`` alone, no extra config)
- **AWS DynamoDB**

Runtime dependencies: ``pymongo`` + ``boto3`` — one official driver per
backend. Everything else (validation, serialization, ULID generation,
buffering, retry/backoff) is stdlib — no pydantic, no orjson, no retry
library.

Why
---

Agent runs produce a lot of ad-hoc logging: prompts, tool outputs,
intermediate steps, errors — often megabytes of it, often right before a
crash. ``nosql_trace`` gives you a single place to send that data that:

- **Never blocks the agent.** ``log_event()`` does dataclass-based
  validation and one local SQLite insert (or a memory-only append) — no
  network round-trip, ever, on the calling thread.
- **Never loses data to a crash.** Every event passes through a local
  WAL-mode SQLite buffer before delivery is attempted, regardless of which
  backend it's headed to. If the process dies before the background flush
  worker gets to it, the next process that starts against the same buffer
  directory recovers and delivers it.
- **Never blows up on a huge payload.** Oversized ``input``/``output``
  fields are truncated or dropped according to per-backend byte limits
  (DynamoDB's 400KB item cap is much smaller than Mongo's 16MB), with the
  fact recorded on the stored event — never an exception in your code.
- **Never raises by default.** Any failure in the logging/delivery path
  (invalid configuration aside, which is validated at ``configure()`` time)
  is swallowed unless you explicitly opt out via ``fail_silently=False``.
- **Reconstructs the call tree**, not just a flat log. ``span()``/
  ``traced()`` automatically link nested events via ``trace_id``/
  ``parent_span_id`` using ``contextvars``, so a single agent run's nested
  steps can be replayed from the stored records alone.
- **Switches backends without touching instrumentation code.** The same
  ``log_event()``/``span()``/``traced()`` calls work unchanged whether you
  point ``configure()`` at MongoDB or DynamoDB.

It's a library, not a service — no UI, no analytics, no tracing
visualization. Just get the data into your NoSQL store of choice, safely.

Install
-------

.. code-block:: bash

   uv add nosql_trace
   # or
   pip install nosql_trace

Requires Python 3.12+ and a reachable MongoDB or DynamoDB instance.

First trace
-----------

.. code-block:: python

   import nosql_trace

   nosql_trace.configure(
       mongo_uri="mongodb://localhost:27017",
       db_name="nosql_trace_demo",
   )

   with nosql_trace.span("run-agent", kind=nosql_trace.EventKind.AGENT_STEP):
       nosql_trace.log_event("tool_call", "search_web", input={"q": "weather"})

   nosql_trace.flush(timeout=5.0)

After this runs, the ``agent_logs`` collection in ``nosql_trace_demo`` has
two documents: the ``search_web`` tool call and the ``run-agent`` span,
with the tool call's ``parent_span_id`` equal to the span's ``span_id``.

``configure()`` starts a background thread that batches and delivers
events; ``flush()`` is a manual blocking flush, useful right before process
exit in runtimes (e.g. serverless) where the built-in ``atexit``/signal
hooks might not fire reliably.

Wrapping existing functions
----------------------------

.. code-block:: python

   @nosql_trace.traced()
   def call_llm(prompt: str) -> str:
       ...

   @nosql_trace.traced("fetch_docs")
   def search_tool(query: str) -> list[dict]:
       ...

``traced()`` is a decorator form of ``span()`` — it defaults the event name
to the wrapped function's ``__qualname__`` if you don't pass one.

Recording an event without a span
-----------------------------------

.. code-block:: python

   nosql_trace.log_event(
       nosql_trace.EventKind.LLM_CALL,
       "chat_completion",
       input={"messages": [...]},
       output={"text": "..."},
       duration_ms=842.3,
       status="ok",
   )

If a ``span()`` is active on the current thread/task, ``trace_id`` and
``parent_span_id`` are filled in automatically — pass them explicitly to
override.

Identity-scoped tracing
------------------------

.. code-block:: python

   with nosql_trace.trace(tenant_id="acme", user_id="u-42", session_id="s-1", workflow_id="research-agent"):
       nosql_trace.log_event("agent_step", "plan")

``trace()`` sets ``session_id``/``user_id``/``tenant_id``/``workflow_id``
(and ``trace_id``, generating one if you don't supply it) for every
``log_event()``/``span()``/``log_llm()`` call made inside the ``with``
block, the same way ``trace_id`` already propagates via ``contextvars``.
All four fields are optional, stored as top-level (not ``metadata``-nested)
fields, and indexed per backend — a MongoDB compound index on
``(tenant_id, session_id, ts)``, a DynamoDB GSI on
``(tenant_id, session_id)`` — so filtering by tenant/user/session/workflow
doesn't require a full scan.

LLM token & cost tracking
--------------------------

.. code-block:: python

   nosql_trace.log_llm(
       model="gpt-5", provider="openai",
       prompt_tokens=300, completion_tokens=400, total_tokens=700,
       latency=812.3, cost={"input": 0.001, "output": 0.004},
       input={"messages": [...]}, output={"text": "..."},
   )

``log_llm()`` is a thin wrapper over ``log_event()`` that stores model,
provider, token counts, latency, and cost as a structured ``llm_usage``
sub-schema. Unlike ``input``/``output``, ``llm_usage`` is **never
truncated or dropped** by the size guardrails — cost data survives even
when the surrounding payload is large enough to be truncated.

Operational health & dead-letter replay
------------------------------------------

.. code-block:: python

   nosql_trace.trace_health()
   # -> {"pending": 12, "failed": 2, "retries": 2, "dead_lettered": 1,
   #     "buffer_size_bytes": 12, "oldest_event_age_s": 4.2}

   nosql_trace.export_dead_letters()  # inspect without removing
   nosql_trace.replay()               # redeliver every dead-lettered event
   nosql_trace.replay_errors()        # redeliver only permanent-classified failures

These wrap the dead-letter table and metrics counters that already back
the crash-recovery/retry machinery — no new storage, just a public API
surface. ``replay()``/``replay_errors()`` reuse the same dedup-by-event-id
delivery path as normal flushing, so already-delivered events are never
duplicated.

Sampling, redaction, and reading traces back
-----------------------------------------------

.. code-block:: python

   nosql_trace.configure(
       mongo_uri="mongodb://localhost:27017",
       db_name="my_app",
       sample_rate=0.1,                         # keep 10% of traces, decided once per trace_id
       redact_callback=lambda event: event,      # mutate/scrub an event before it's buffered; return None to drop it
   )

   nosql_trace.get_trace(trace_id)                            # all events for a trace, ts-ascending
   nosql_trace.list_traces(tenant_id="acme", limit=50)         # recent trace summaries for a tenant

``sample_rate`` (default ``1.0``) makes an all-or-nothing decision per
``trace_id`` — every event in a sampled-out trace is skipped before it
ever reaches the buffer, so partial traces never happen.
``redact_callback`` runs before the size guardrails, on every event,
regardless of sampling. ``get_trace()``/``list_traces()`` return ``[]`` if
unconfigured or if the active sink doesn't implement the read path (a
WARNING is logged in that case, not raised).

SDK auto-instrumentation (opt-in extras)
--------------------------------------------

.. code-block:: bash

   uv add "nosql_trace[openai]"   # or [anthropic], [langchain], [crewai], [agno], [llama-index], [pydantic-ai]

.. code-block:: python

   from nosql_trace.integrations.openai import trace_openai

   client = trace_openai()(OpenAI())
   client.chat.completions.create(model="gpt-5", messages=[...])  # automatically traced via log_llm()

Each of the seven decorators (``trace_openai``, ``trace_anthropic``,
``trace_langchain``, ``trace_crewai``, ``trace_agno``, ``trace_llamaindex``,
``trace_pydanticai``) lives in its own module under
``nosql_trace.integrations`` and is never imported by the base package —
installing ``nosql_trace`` with no extras adds zero new runtime
dependencies. Using a decorator whose extra isn't installed raises a
``ConfigurationError`` naming the ``pip install`` command needed, instead
of an opaque ``ImportError``. Wrapped calls always return the original
value and propagate the original exception unchanged.
