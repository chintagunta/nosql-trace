import mongomock
import pytest

import nosql_trace


class _FakeUsage:
    def __init__(self):
        self.input_tokens = 15
        self.output_tokens = 25


class _FakeResponse:
    def __init__(self):
        self.usage = _FakeUsage()


class _FakeMessages:
    def create(self, **kwargs):
        return _FakeResponse()


class _FakeAnthropicClient:
    def __init__(self):
        self.messages = _FakeMessages()


@pytest.fixture(autouse=True)
def configured(monkeypatch, tmp_path):
    monkeypatch.setattr("nosql_trace.sink.mongo_sink.MongoClient", mongomock.MongoClient)
    nosql_trace.configure(
        mongo_uri="mongodb://localhost/",
        db_name="testdb",
        buffer_path=str(tmp_path / "buf_{pid}.db"),
        flush_interval_s=100,
    )
    yield
    import nosql_trace.config as config_module

    if config_module._runtime.worker is not None:
        config_module._runtime.worker.stop()
    config_module._runtime.config = None
    config_module._runtime.buffer = None
    config_module._runtime.sink = None
    config_module._runtime.worker = None


def test_trace_anthropic_records_llm_call(fake_sdk):
    fake_sdk("anthropic")
    from nosql_trace.integrations.anthropic import trace_anthropic

    client = trace_anthropic()(_FakeAnthropicClient())
    client.messages.create(model="claude-4", messages=[])
    nosql_trace.flush(timeout=5.0)

    from nosql_trace.config import get_runtime

    docs = list(get_runtime().sink._collection.find({"kind": "llm_call"}))
    assert len(docs) == 1
    assert docs[0]["llm_usage"]["provider"] == "anthropic"
    assert docs[0]["llm_usage"]["prompt_tokens"] == 15
    assert docs[0]["llm_usage"]["completion_tokens"] == 25
    assert docs[0]["llm_usage"]["total_tokens"] == 40
