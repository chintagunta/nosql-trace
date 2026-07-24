from nosql_trace.integrations._common import require_extra, wrap_call

require_extra("anthropic")


def _model_of(*args, **kwargs) -> str:
    return kwargs.get("model", "unknown")


def _usage_of(response) -> dict:
    usage = getattr(response, "usage", None)
    if usage is None:
        return {}
    prompt = getattr(usage, "input_tokens", None)
    completion = getattr(usage, "output_tokens", None)
    total = (prompt + completion) if prompt is not None and completion is not None else None
    return {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": total}


def trace_anthropic():
    """Wraps an Anthropic client so `messages.create()` calls are
    automatically traced via log_llm() (FR-011). Requires the `anthropic`
    extra."""

    def wrap(client):
        client.messages.create = wrap_call(
            client.messages.create,
            provider="anthropic",
            span_name="anthropic.messages.create",
            model_of=_model_of,
            usage_of=_usage_of,
        )
        return client

    return wrap
