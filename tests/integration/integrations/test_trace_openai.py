import mongomock
import pytest

import nosql_trace


class _FakeUsage:
    def __init__(self):
        self.prompt_tokens = 10
        self.completion_tokens = 20
        self.total_tokens = 30


class _FakeResponse:
    def __init__(self):
        self.usage = _FakeUsage()


class _FakeCompletions:
    def __init__(self, *, raise_exc=None):
        self.raise_exc = raise_exc
        self.calls = 0

    def create(self, **kwargs):
        self.calls += 1
        if self.raise_exc:
            raise self.raise_exc
        return _FakeResponse()


class _FakeChat:
    def __init__(self, *, raise_exc=None):
        self.completions = _FakeCompletions(raise_exc=raise_exc)


class _FakeOpenAIClient:
    def __init__(self, *, raise_exc=None):
        self.chat = _FakeChat(raise_exc=raise_exc)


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


def test_trace_openai_records_llm_call_without_manual_log_call(fake_sdk):
    fake_sdk("openai")
    from nosql_trace.integrations.openai import trace_openai

    client = trace_openai()(_FakeOpenAIClient())
    response = client.chat.completions.create(model="gpt-5", messages=[{"role": "user", "content": "hi"}])
    nosql_trace.flush(timeout=5.0)

    from nosql_trace.config import get_runtime

    docs = list(get_runtime().sink._collection.find({"kind": "llm_call"}))
    assert len(docs) == 1
    assert docs[0]["llm_usage"]["model"] == "gpt-5"
    assert docs[0]["llm_usage"]["provider"] == "openai"
    assert docs[0]["llm_usage"]["prompt_tokens"] == 10
    assert isinstance(response, _FakeResponse)


def test_trace_openai_passes_through_exception_and_records_error(fake_sdk):
    fake_sdk("openai")
    from nosql_trace.integrations.openai import trace_openai

    boom = RuntimeError("api down")
    client = trace_openai()(_FakeOpenAIClient(raise_exc=boom))

    with pytest.raises(RuntimeError, match="api down"):
        client.chat.completions.create(model="gpt-5", messages=[])
    nosql_trace.flush(timeout=5.0)

    from nosql_trace.config import get_runtime

    docs = list(get_runtime().sink._collection.find({"kind": "llm_call"}))
    assert len(docs) == 1
    assert docs[0]["status"] == "error"
    assert "api down" in docs[0]["error"]


def test_missing_openai_extra_raises_before_wrapping(fake_sdk):
    # No fake_sdk("openai") call here -- extra genuinely absent.
    import sys

    sys.modules.pop("openai", None)
    sys.modules.pop("nosql_trace.integrations.openai", None)
    from nosql_trace.errors import ConfigurationError

    with pytest.raises(ConfigurationError):
        import nosql_trace.integrations.openai  # noqa: F401


def test_nesting_openai_inside_langchain_span_produces_linked_not_duplicate_events(fake_sdk):
    fake_sdk("openai")
    fake_sdk("langchain_core")
    from nosql_trace.integrations.langchain import trace_langchain
    from nosql_trace.integrations.openai import trace_openai

    openai_client = trace_openai()(_FakeOpenAIClient())

    class _FakeRunnable:
        model = "outer-runnable"

        def invoke(self, *args, **kwargs):
            openai_client.chat.completions.create(model="gpt-5", messages=[])
            return "outer-result"

    runnable = trace_langchain()(_FakeRunnable())
    runnable.invoke("do the thing")
    nosql_trace.flush(timeout=5.0)

    from nosql_trace.config import get_runtime

    llm_docs = list(get_runtime().sink._collection.find({"kind": "llm_call"}))
    step_docs = list(get_runtime().sink._collection.find({"kind": "agent_step"}))
    # One llm_call + one agent_step per layer (langchain, openai) -- each
    # layer's own event, not a duplicate of the other layer's event.
    assert len(llm_docs) == 2
    assert len(step_docs) == 2

    outer_step = next(d for d in step_docs if d["name"] == "langchain.invoke")
    inner_step = next(d for d in step_docs if d["name"] == "openai.chat.completions.create")
    outer_llm = next(d for d in llm_docs if d["llm_usage"]["provider"] == "langchain")
    inner_llm = next(d for d in llm_docs if d["llm_usage"]["provider"] == "openai")

    assert outer_step["parent_span_id"] is None
    assert inner_step["parent_span_id"] == outer_step["span_id"]  # inner span nested under outer
    assert outer_llm["parent_span_id"] == outer_step["span_id"]  # each layer's llm_call is its own span's child
    assert inner_llm["parent_span_id"] == inner_step["span_id"]
