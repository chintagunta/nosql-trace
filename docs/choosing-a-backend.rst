Choosing a backend
====================

.. code-block:: python

   # MongoDB (default) — also covers DocumentDB, Cosmos DB Mongo API, FerretDB
   nosql_trace.configure(
       backend="mongodb",           # default, can be omitted
       mongo_uri="mongodb://localhost:27017",
       db_name="my_app",
   )

   # AWS DynamoDB
   nosql_trace.configure(
       backend="dynamodb",
       dynamo_table_name="agent_logs",
       dynamo_region="us-east-1",   # optional; falls back to boto3's normal region resolution
   )

``log_event()``/``span()``/``traced()``/``flush()`` are identical
regardless of ``backend`` — nothing in your instrumentation code needs to
change if you switch. An invalid ``backend`` value or a missing
backend-required setting (e.g. ``dynamo_table_name`` when
``backend="dynamodb"``) raises immediately from ``configure()``, never
discovered later via a silent delivery failure.

.. note::
   Size guardrails apply the **active backend's own limits** — an event
   that fits comfortably under MongoDB's defaults may still be truncated
   when delivered to DynamoDB, because DynamoDB's item-size limit (400KB)
   is much smaller than MongoDB's (16MB). This is expected, not a bug.

MongoDB-API-compatible flavors
----------------------------------

Amazon DocumentDB, Azure Cosmos DB's Mongo API, and FerretDB all speak the
MongoDB wire protocol, so they work with ``backend="mongodb"`` and no
other code changes — just point ``mongo_uri`` at them. If a specific
flavor doesn't support one of the library's optional index setups,
``configure()`` still succeeds (the gap is recorded locally, not raised).
