import boto3
import pytest
from moto import mock_aws

from nosql_trace.config import Config
from nosql_trace.sink.dynamo_sink import DynamoSink

TABLE_NAME = "agentlogs-identity-test"


@pytest.fixture
def dynamo_table():
    with mock_aws():
        client = boto3.client("dynamodb", region_name="us-east-1")
        client.create_table(
            TableName=TABLE_NAME,
            KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        yield client


@pytest.fixture
def sink(dynamo_table):
    config = Config(backend="dynamodb", dynamo_table_name=TABLE_NAME, dynamo_region="us-east-1")
    s = DynamoSink(config)
    yield s
    s.close()


def test_ensure_indexes_creates_tenant_session_gsi(sink, dynamo_table):
    sink.ensure_indexes()
    description = dynamo_table.describe_table(TableName=TABLE_NAME)["Table"]
    gsi_names = {gsi["IndexName"] for gsi in description.get("GlobalSecondaryIndexes", [])}
    assert any("tenant" in name for name in gsi_names), gsi_names


def test_ensure_indexes_gsi_creation_is_idempotent(sink):
    sink.ensure_indexes()
    sink.ensure_indexes()  # must not raise on the second call (ResourceInUseException tolerated)
