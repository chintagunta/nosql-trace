from nosql_trace.integrations._common import require_extra, wrap_call

require_extra("openai")


def _model_of(*args, **kwargs) -> str:
    return kwargs.get("model", "unknown")


def _usage_of(response) -> dict:
    usage = getattr(response, "usage", None)
    if usage is None:
        return {}
    return {
        "prompt_tokens": getattr(usage, "prompt_tokens", None),
        "completion_tokens": getattr(usage, "completion_tokens", None),
        "total_tokens": getattr(usage, "total_tokens", None),
    }


def trace_openai():
    """Wraps an OpenAI client so `chat.completions.create()` calls are
    automatically traced via log_llm(), with no manual log_event()/log_llm()
    call needed at the call site (FR-011). Requires the `openai` extra."""

    def wrap(client):
        client.chat.completions.create = wrap_call(
            client.chat.completions.create,
            provider="openai",
            span_name="openai.chat.completions.create",
            model_of=_model_of,
            usage_of=_usage_of,
        )
        return client

    return wrap
