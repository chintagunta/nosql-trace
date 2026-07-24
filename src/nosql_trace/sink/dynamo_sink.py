import logging
import time
from decimal import Decimal

import boto3
from botocore.exceptions import ClientError

from nosql_trace._internal.metrics import Metrics
from nosql_trace.config import Config
from nosql_trace.errors import ConfigurationError, DeliveryError
from nosql_trace.models import LogEvent

_logger = logging.getLogger("nosql_trace")

_DYNAMO_BATCH_LIMIT = 25
_GSI_NAME = "tenant_id-session_id-index"

_PERMANENT_ERROR_CODES = {
    "ValidationException",
    "AccessDeniedException",
    "ResourceNotFoundException",
}


def _floats_to_decimal(value):
    """DynamoDB's boto3 resource API rejects native float; Decimal is
    required for all numeric attribute values."""
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: _floats_to_decimal(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_floats_to_decimal(v) for v in value]
    return value


def _to_dynamo_item(event: LogEvent, *, ttl_seconds: int | None) -> dict:
    doc = event.to_mongo_doc()
    doc["id"] = doc.pop("_id")
    doc["ts"] = doc["ts"].isoformat()
    if ttl_seconds is not None:
        doc["expires_at"] = int(time.time()) + ttl_seconds
    return {k: _floats_to_decimal(v) for k, v in doc.items() if v is not None}


class DynamoSink:
    def __init__(self, config: Config, metrics: Metrics | None = None):
        self._config = config
        self._metrics = metrics or Metrics()
        self.max_batch_size = min(config.batch_size, _DYNAMO_BATCH_LIMIT)
        self._resource = boto3.resource(
            "dynamodb",
            region_name=config.dynamo_region,
            endpoint_url=config.dynamo_endpoint_url,
        )
        self._table = self._resource.Table(config.dynamo_table_name)

    def write(self, events: list[LogEvent]) -> None:
        if not events:
            return
        try:
            with self._table.batch_writer(overwrite_by_pkeys=["id"]) as batch:
                for event in events:
                    batch.put_item(Item=_to_dynamo_item(event, ttl_seconds=self._config.ttl_seconds))
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            transient = code not in _PERMANENT_ERROR_CODES
            raise DeliveryError(str(exc), transient=transient) from exc

    def ensure_indexes(self) -> None:
        """Verifies the configured table exists, then attempts to add a
        tenant_id/session_id GSI via update_table -- the closest DynamoDB
        analogue of Mongo's on-demand ensure_indexes(), tolerating
        ResourceInUseException the same way Mongo's ensure_indexes()
        tolerates unsupported index options on Mongo-API-compatible
        flavors. GSI creation is asynchronous (CREATING status) and not
        immediately queryable (see research.md)."""
        try:
            self._table.load()
        except ClientError as exc:
            raise ConfigurationError(f"dynamo_table_name {self._config.dynamo_table_name!r} unreachable: {exc}") from exc

        existing = {gsi["IndexName"] for gsi in (self._table.global_secondary_indexes or [])}
        if _GSI_NAME in existing:
            return
        try:
            self._table.update(
                AttributeDefinitions=[
                    {"AttributeName": "tenant_id", "AttributeType": "S"},
                    {"AttributeName": "session_id", "AttributeType": "S"},
                ],
                GlobalSecondaryIndexUpdates=[
                    {
                        "Create": {
                            "IndexName": _GSI_NAME,
                            "KeySchema": [
                                {"AttributeName": "tenant_id", "KeyType": "HASH"},
                                {"AttributeName": "session_id", "KeyType": "RANGE"},
                            ],
                            "Projection": {"ProjectionType": "ALL"},
                        }
                    }
                ],
            )
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code != "ResourceInUseException":
                raise

        if self._config.ttl_seconds is not None:
            self._enable_ttl()

    def _enable_ttl(self) -> None:
        """Attempts update_time_to_live; tolerates it already being enabled
        the same way GSI creation tolerates ResourceInUseException --
        failures are logged and counted, never fatal (FR-009, research R8)."""
        try:
            self._resource.meta.client.update_time_to_live(
                TableName=self._config.dynamo_table_name,
                TimeToLiveSpecification={"Enabled": True, "AttributeName": "expires_at"},
            )
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code == "ValidationException":
                return  # already enabled on this attribute
            _logger.warning("nosql_trace: failed to enable Dynamo TTL: %s", exc)
            self._metrics.inc_index_failures()

    def read_trace(self, trace_id: str) -> list[dict]:
        """No dedicated index on trace_id for DynamoDB; falls back to a
        filtered scan (FR-016, research R13)."""
        from boto3.dynamodb.conditions import Attr

        resp = self._table.scan(FilterExpression=Attr("trace_id").eq(trace_id))
        items = resp.get("Items", [])
        items.sort(key=lambda i: i["ts"])
        return [dict(i) for i in items]

    def list_traces(
        self, *, tenant_id: str | None = None, session_id: str | None = None, limit: int = 100
    ) -> list[dict]:
        from boto3.dynamodb.conditions import Key

        items: list[dict]
        if tenant_id is not None and self._gsi_is_active():
            key_condition = Key("tenant_id").eq(tenant_id)
            if session_id is not None:
                key_condition = key_condition & Key("session_id").eq(session_id)
            resp = self._table.query(IndexName=_GSI_NAME, KeyConditionExpression=key_condition)
            items = resp.get("Items", [])
        else:
            if tenant_id is not None:
                _logger.warning(
                    "nosql_trace: tenant_id-session_id GSI not yet active, falling back to scan for list_traces()"
                )
            scan_kwargs = {}
            filters = []
            from boto3.dynamodb.conditions import Attr as _Attr

            if tenant_id is not None:
                filters.append(_Attr("tenant_id").eq(tenant_id))
            if session_id is not None:
                filters.append(_Attr("session_id").eq(session_id))
            if filters:
                expr = filters[0]
                for f in filters[1:]:
                    expr = expr & f
                scan_kwargs["FilterExpression"] = expr
            resp = self._table.scan(**scan_kwargs)
            items = resp.get("Items", [])

        by_trace: dict[str, dict] = {}
        for item in items:
            trace_id = item.get("trace_id")
            if trace_id is None:
                continue
            existing = by_trace.get(trace_id)
            if existing is None or item["ts"] > existing["last_ts"]:
                by_trace[trace_id] = {
                    "trace_id": trace_id,
                    "tenant_id": item.get("tenant_id"),
                    "session_id": item.get("session_id"),
                    "last_ts": item["ts"],
                }
        results = sorted(by_trace.values(), key=lambda r: r["last_ts"], reverse=True)
        return results[:limit]

    def _gsi_is_active(self) -> bool:
        self._table.reload()
        for gsi in self._table.global_secondary_indexes or []:
            if gsi["IndexName"] == _GSI_NAME:
                return gsi.get("IndexStatus") == "ACTIVE"
        return False

    def close(self) -> None:
        pass
