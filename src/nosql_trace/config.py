from dataclasses import dataclass, field
from typing import Literal

from nosql_trace.errors import ConfigurationError
from nosql_trace.models import DropCallback

_SUPPORTED_BACKENDS = ("mongodb", "dynamodb")

# Backend-aware defaults, applied only when the caller didn't override.
# DynamoDB's hard item limit is 400KB; 380KB leaves headroom for
# attribute-name/type overhead (see research.md).
_BACKEND_MAX_FIELD_BYTES = {"mongodb": 64 * 1024, "dynamodb": 32 * 1024}
_BACKEND_MAX_DOC_BYTES = {"mongodb": 512 * 1024, "dynamodb": 380 * 1024}


@dataclass
class Config:
    backend: Literal["mongodb", "dynamodb"] = "mongodb"

    # mongodb (also covers Mongo-API-compatible flavors via mongo_uri)
    mongo_uri: str | None = None
    db_name: str | None = None
    collection_name: str = "agent_logs"

    # dynamodb
    dynamo_table_name: str | None = None
    dynamo_region: str | None = None
    dynamo_endpoint_url: str | None = None

    # buffer
    buffer_path: str = "./.nosql_trace/buffer_{pid}.db"
    max_buffer_bytes: int = 512 * 1024 * 1024
    max_field_bytes: int | None = None
    max_doc_bytes: int | None = None

    # flush worker
    batch_size: int = 500
    flush_interval_s: float = 2.0
    max_retries: int = 8
    backoff_base_s: float = 0.5
    backoff_max_s: float = 60.0

    # mongo
    write_concern: str | int = 1
    insert_ordered: bool = False
    connect_timeout_ms: int = 5000
    server_selection_timeout_ms: int = 5000
    ttl_seconds: int | None = None

    # behavior
    fail_silently: bool = True
    on_drop_callback: DropCallback | None = None

    def __post_init__(self) -> None:
        if self.backend not in _SUPPORTED_BACKENDS:
            raise ConfigurationError(
                f"invalid backend: {self.backend!r}; supported backends: {_SUPPORTED_BACKENDS}"
            )
        if self.backend == "mongodb":
            if not self.mongo_uri:
                raise ConfigurationError("mongo_uri is required when backend='mongodb'")
            if not self.db_name:
                raise ConfigurationError("db_name is required when backend='mongodb'")
        elif self.backend == "dynamodb":
            if not self.dynamo_table_name:
                raise ConfigurationError("dynamo_table_name is required when backend='dynamodb'")

        if self.max_field_bytes is None:
            self.max_field_bytes = _BACKEND_MAX_FIELD_BYTES[self.backend]
        if self.max_doc_bytes is None:
            self.max_doc_bytes = _BACKEND_MAX_DOC_BYTES[self.backend]

        if self.batch_size <= 0:
            raise ConfigurationError("batch_size must be positive")
        if self.max_retries <= 0:
            raise ConfigurationError("max_retries must be positive")


class _Runtime:
    """Module-level singleton wiring config + buffer + sink + worker.
    Populated by configure(); consumed by api.py."""

    config: Config | None = None
    buffer = None
    sink = None
    worker = None


_runtime = _Runtime()


def get_runtime() -> _Runtime:
    return _runtime


def _build_sink(config: Config):
    if config.backend == "dynamodb":
        from nosql_trace.sink.dynamo_sink import DynamoSink

        return DynamoSink(config)
    from nosql_trace.sink.mongo_sink import MongoSink

    return MongoSink(config)


def configure(**kwargs) -> None:
    from nosql_trace.buffer.sqlite_buffer import SQLiteBuffer
    from nosql_trace.worker import lifecycle
    from nosql_trace.worker.flush_worker import FlushWorker

    new_config = Config(**kwargs)

    if _runtime.worker is not None:
        _runtime.worker.stop()
    if _runtime.buffer is not None:
        _runtime.buffer.close()
    if _runtime.sink is not None:
        _runtime.sink.close()

    def _on_drop(event, reason):
        if new_config.on_drop_callback:
            new_config.on_drop_callback(event, reason)

    buffer = SQLiteBuffer(
        new_config.buffer_path,
        max_buffer_bytes=new_config.max_buffer_bytes,
        on_drop=_on_drop,
    )
    sink = _build_sink(new_config)
    sink.ensure_indexes()
    worker = FlushWorker(buffer, sink, new_config)
    worker.start()
    lifecycle.register(worker)

    _runtime.config = new_config
    _runtime.buffer = buffer
    _runtime.sink = sink
    _runtime.worker = worker
