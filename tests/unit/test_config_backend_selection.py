import pytest

from nosql_trace.config import Config
from nosql_trace.errors import ConfigurationError


def test_mongodb_backend_keeps_original_defaults():
    config = Config(mongo_uri="mongodb://localhost/", db_name="d")
    assert config.max_field_bytes == 64 * 1024
    assert config.max_doc_bytes == 512 * 1024


def test_dynamodb_backend_gets_smaller_defaults():
    config = Config(backend="dynamodb", dynamo_table_name="t")
    assert config.max_field_bytes == 32 * 1024
    assert config.max_doc_bytes == 380 * 1024


def test_explicit_override_wins_over_backend_default():
    config = Config(backend="dynamodb", dynamo_table_name="t", max_doc_bytes=1024)
    assert config.max_doc_bytes == 1024


def test_invalid_backend_raises_naming_value_and_supported_options():
    with pytest.raises(ConfigurationError) as exc_info:
        Config(backend="redis")
    message = str(exc_info.value)
    assert "redis" in message
    assert "mongodb" in message
    assert "dynamodb" in message


def test_missing_dynamo_table_name_raises_naming_the_missing_setting():
    with pytest.raises(ConfigurationError) as exc_info:
        Config(backend="dynamodb")
    assert "dynamo_table_name" in str(exc_info.value)


def test_missing_mongo_settings_raises():
    with pytest.raises(ConfigurationError):
        Config(backend="mongodb")
