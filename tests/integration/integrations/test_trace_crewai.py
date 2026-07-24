import mongomock
import pytest

import nosql_trace


class _FakeResponse:
    def __init__(self):
        self.token_usage = {"prompt_tokens": 8, "completion_tokens": 9, "total_tokens": 17}


class _FakeCrew:
    model = "crew-model"

    def kickoff(self, *args, **kwargs):
        return _FakeResponse()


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


def test_trace_crewai_records_llm_call(fake_sdk):
    fake_sdk("crewai")
    from nosql_trace.integrations.crewai import trace_crewai

    crew = trace_crewai()(_FakeCrew())
    crew.kickoff()
    nosql_trace.flush(timeout=5.0)

    from nosql_trace.config import get_runtime

    docs = list(get_runtime().sink._collection.find({"kind": "llm_call"}))
    assert len(docs) == 1
    assert docs[0]["llm_usage"]["provider"] == "crewai"
    assert docs[0]["llm_usage"]["total_tokens"] == 17
