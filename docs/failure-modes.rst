Failure modes & guarantees
=============================

.. list-table::
   :header-rows: 1
   :widths: 35 65

   * - Scenario
     - Behavior
   * - Backend temporarily unreachable or throttling
     - Events accumulate in the local SQLite buffer (bounded by
       ``max_buffer_bytes``), retried with exponential backoff — no data
       loss up to the cap. Applies equally to Mongo network errors and
       DynamoDB throttling.
   * - Process crash after ``log_event()``, before flush
     - Recovered automatically the next time a process starts pointed at
       the same ``buffer_path`` directory.
   * - Process crash mid-flush (after backend write, before local ack)
     - The retried write hits the same event id — MongoDB rejects it as a
       duplicate key (no double-count); DynamoDB overwrites the item with
       identical content (same net effect, no duplicate item).
   * - Oversized or malformed ``input``/``output``
     - Truncated (with ``metadata["_truncated"]``/``_original_bytes``) or,
       if the whole record is still too big, dropped from the record
       entirely (``metadata["_dropped"]``) — using the active backend's
       own size limits — never raised, never blocks.
   * - Sustained outage beyond disk cap
     - Oldest buffered events are evicted first (a documented, bounded
       data-loss mode); ``on_drop_callback`` fires so you can alert on it.
   * - Malformed/permanently-rejected record (validation error, bad
       table/collection, access denied)
     - Classified as non-retryable and moved to a local dead-letter table
       instead of retried forever.
   * - Invalid ``backend`` or missing backend-required setting
     - Raised immediately from ``configure()`` — never discovered later
       via a silent delivery failure.
   * - Calling thread performance
     - Bounded to validation + one SQLite insert (or a memory-only append
       when ``durable_push=False``) — no network I/O, no backend
       round-trip, ever, on the hot path.
