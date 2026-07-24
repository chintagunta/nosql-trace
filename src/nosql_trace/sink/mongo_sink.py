from pymongo import MongoClient
from pymongo.errors import BulkWriteError, PyMongoError

from nosql_trace._internal.metrics import Metrics
from nosql_trace.config import Config
from nosql_trace.errors import DeliveryError
from nosql_trace.models import LogEvent

_TRANSIENT_ERROR_CODES = {
    6,  # HostUnreachable
    7,  # HostNotFound
    89,  # NetworkTimeout
    91,  # ShutdownInProgress
    189,  # PrimarySteppedDown
}

_DUPLICATE_KEY_CODE = 11000


class MongoSink:
    def __init__(self, config: Config, metrics: Metrics | None = None):
        self._config = config
        self._metrics = metrics or Metrics()
        self.max_batch_size = config.batch_size
        self._client: MongoClient = MongoClient(
            config.mongo_uri,
            connectTimeoutMS=config.connect_timeout_ms,
            serverSelectionTimeoutMS=config.server_selection_timeout_ms,
            w=config.write_concern,
        )
        self._collection = self._client[config.db_name][config.collection_name]

    def write(self, events: list[LogEvent]) -> None:
        if not events:
            return
        docs = [e.to_mongo_doc() for e in events]
        try:
            self._collection.insert_many(docs, ordered=self._config.insert_ordered)
        except BulkWriteError as exc:
            write_errors = exc.details.get("writeErrors", [])
            non_duplicate = [e for e in write_errors if e.get("code") != _DUPLICATE_KEY_CODE]
            if not non_duplicate:
                return
            transient = any(e.get("code") in _TRANSIENT_ERROR_CODES for e in non_duplicate)
            raise DeliveryError(str(non_duplicate), transient=transient) from exc
        except PyMongoError as exc:
            raise DeliveryError(str(exc), transient=True) from exc

    def ensure_indexes(self) -> None:
        """Creates each index independently so an option unsupported by a
        Mongo-API-compatible flavor (DocumentDB, Cosmos DB Mongo API,
        FerretDB) skips that one index instead of aborting setup (FR-007)."""
        index_specs = [
            ([("trace_id", 1), ("ts", 1)], {}),
            ([("kind", 1), ("ts", 1)], {}),
            ([("tenant_id", 1), ("session_id", 1), ("ts", 1)], {}),
        ]
        if self._config.ttl_seconds is not None:
            index_specs.append(("ts", {"expireAfterSeconds": self._config.ttl_seconds}))

        for keys, options in index_specs:
            try:
                self._collection.create_index(keys, **options)
            except PyMongoError:
                self._metrics.inc_dropped()

    def read_trace(self, trace_id: str) -> list[dict]:
        docs = self._collection.find({"trace_id": trace_id}).sort("ts", 1)
        return [_from_mongo_doc(d) for d in docs]

    def list_traces(
        self, *, tenant_id: str | None = None, session_id: str | None = None, limit: int = 100
    ) -> list[dict]:
        match: dict = {}
        if tenant_id is not None:
            match["tenant_id"] = tenant_id
        if session_id is not None:
            match["session_id"] = session_id
        pipeline = [
            *([{"$match": match}] if match else []),
            {"$sort": {"ts": -1}},
            {
                "$group": {
                    "_id": "$trace_id",
                    "trace_id": {"$first": "$trace_id"},
                    "tenant_id": {"$first": "$tenant_id"},
                    "session_id": {"$first": "$session_id"},
                    "last_ts": {"$first": "$ts"},
                }
            },
            {"$sort": {"last_ts": -1}},
            {"$limit": limit},
        ]
        results = list(self._collection.aggregate(pipeline))
        for r in results:
            r.pop("_id", None)
        return results

    def close(self) -> None:
        self._client.close()


def _from_mongo_doc(doc: dict) -> dict:
    doc = dict(doc)
    doc["id"] = doc.pop("_id")
    return doc
