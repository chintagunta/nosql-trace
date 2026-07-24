Configuration
===============

.. code-block:: python

   nosql_trace.configure(
       backend="mongodb",                  # "mongodb" (default) or "dynamodb"

       # mongodb (also covers Mongo-API-compatible flavors)
       mongo_uri="mongodb://localhost:27017",
       db_name="my_app",
       collection_name="agent_logs",       # default

       # dynamodb (used when backend="dynamodb")
       dynamo_table_name="agent_logs",
       dynamo_region="us-east-1",
       dynamo_endpoint_url=None,           # override for local DynamoDB / testing

       # local durable buffer
       buffer_path="./.nosql_trace/buffer_{pid}.db",  # {pid} is filled in per process
       max_buffer_bytes=512 * 1024 * 1024, # disk cap; oldest events evicted first beyond this
       max_field_bytes=None,               # per input/output field; defaults per backend if unset
       max_doc_bytes=None,                 # whole-record cap; defaults per backend if unset
       #   mongodb defaults: max_field_bytes=64KB, max_doc_bytes=512KB (safely under Mongo's 16MB hard limit)
       #   dynamodb defaults: max_field_bytes=32KB, max_doc_bytes=380KB (safely under Dynamo's 400KB hard item limit)

       # background flush worker
       batch_size=500,                     # capped to 25 automatically when backend="dynamodb"
       flush_interval_s=2.0,
       max_retries=8,                      # attempts before a row moves to the dead-letter table
       backoff_base_s=0.5,
       backoff_max_s=60.0,

       # write coalescing (hot-path latency; see Performance)
       durable_push=False,                 # False (default): log_event() never commits to SQLite on the
                                            #   caller thread; True restores the old per-event commit
       commit_batch_size=200,              # staged events committed together once this many accumulate
       commit_interval_s=0.2,              # ...or once this long has passed, whichever comes first

       # mongo driver (only used when backend="mongodb")
       write_concern=1,
       insert_ordered=False,
       connect_timeout_ms=5000,
       server_selection_timeout_ms=5000,
       ttl_seconds=None,                   # sets a TTL index (mongo) / expires_at + table TTL (dynamo)

       # sampling & redaction
       sample_rate=1.0,                    # 0.0-1.0; per-trace_id, deterministic, all-or-nothing
       redact_callback=None,               # (LogEvent) -> LogEvent | None; None return drops the event

       # behavior
       fail_silently=True,                 # False makes log_event()/span() raise on internal errors
       on_drop_callback=lambda event, reason: alert(event, reason),  # called when an event is evicted/dropped
   )

.. note::
   **Release note:** ``durable_push`` defaults to ``False``, trading a
   bounded crash window (at most ``commit_batch_size`` events staged in
   memory, never committed to the local SQLite buffer) for a
   ``log_event()`` call that never blocks on disk I/O. If your workload
   needs the old zero-loss-on-crash guarantee more than it needs hot-path
   latency, set ``durable_push=True``.

Calling ``configure()`` again is safe and idempotent — it drains and
restarts the background worker under the new configuration rather than
leaving two delivery paths running. Events already sitting in the local
buffer from before a backend switch are delivered to whichever backend is
active when they flush (no retroactive re-routing).
