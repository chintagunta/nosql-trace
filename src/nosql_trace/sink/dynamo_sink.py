from decimal import Decimal

import boto3
from botocore.exceptions import ClientError

from nosql_trace.config import Config
from nosql_trace.errors import ConfigurationError, DeliveryError
from nosql_trace.models import LogEvent

_DYNAMO_BATCH_LIMIT = 25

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


def _to_dynamo_item(event: LogEvent) -> dict:
    doc = event.to_mongo_doc()
    doc["id"] = doc.pop("_id")
    doc["ts"] = doc["ts"].isoformat()
    return {k: _floats_to_decimal(v) for k, v in doc.items() if v is not None}


class DynamoSink:
    def __init__(self, config: Config):
        self._config = config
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
                    batch.put_item(Item=_to_dynamo_item(event))
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            transient = code not in _PERMANENT_ERROR_CODES
            raise DeliveryError(str(exc), transient=transient) from exc

    def ensure_indexes(self) -> None:
        """Verifies the configured table exists; DynamoDB has no secondary
        index equivalent of Mongo's ensure_indexes() to set up on demand
        here (indexes are defined at table-creation time), so this is a
        table-reachability check."""
        try:
            self._table.load()
        except ClientError as exc:
            raise ConfigurationError(f"dynamo_table_name {self._config.dynamo_table_name!r} unreachable: {exc}") from exc

    def close(self) -> None:
        pass
