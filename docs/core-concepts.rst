Core concepts
===============

.. list-table::
   :header-rows: 1
   :widths: 20 80

   * - Concept
     - What it is
   * - **Event**
     - One recorded occurrence: an LLM call, tool call, agent step, or
       custom event. Carries a ULID ``id``, timestamp, ``kind``, optional
       ``trace_id``/``span_id``/``parent_span_id``, ``input``/``output``/
       ``metadata`` dicts, ``duration_ms``, and ``status`` (``"ok"``/
       ``"error"``).
   * - **Trace**
     - All events sharing a ``trace_id`` — one end-to-end agent run.
   * - **Span**
     - A named unit of work (``span()``/``traced()``) that produces
       exactly one event on completion and sets ``parent_span_id`` for
       anything logged inside it.
   * - **Buffer**
     - Local durable queue (SQLite, WAL mode) that every event passes
       through before delivery, regardless of destination — this is what
       makes crash recovery possible.
   * - **Sink**
     - The destination backend — ``MongoSink`` (batched ``insert_many``,
       dedup-by-``_id``) or ``DynamoSink`` (batched ``batch_writer``,
       dedup via idempotent overwrite keyed on the event id).
   * - **Flush worker**
     - Background daemon thread that pulls batches off the buffer and
       writes them to the active sink, with retry/backoff and a circuit
       breaker for sustained outages; caps its batch size to whatever the
       sink advertises (DynamoDB's hard 25-item ``batch_write_item`` limit
       vs Mongo's configurable ``batch_size``).

Both the buffer and the sink are defined behind small ``Protocol``
interfaces (``BufferBackend``, ``SinkBackend``), which is what makes
adding a destination (like DynamoDB) additive rather than a rewrite — the
public API, buffer, worker, and lifecycle hooks are untouched by backend
choice.
