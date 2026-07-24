from nosql_trace.integrations._common import require_extra, wrap_method

require_extra("pydantic-ai", "pydantic_ai")


def _usage_of(response) -> dict:
    usage_fn = getattr(response, "usage", None)
    usage = usage_fn() if callable(usage_fn) else usage_fn
    if usage is None:
        return {}
    get = usage.get if isinstance(usage, dict) else lambda k, default=None: getattr(usage, k, default)
    return {
        "prompt_tokens": get("request_tokens"),
        "completion_tokens": get("response_tokens"),
        "total_tokens": get("total_tokens"),
    }


def trace_pydanticai():
    """Wraps a PydanticAI `Agent`'s `run_sync()` method so each run is
    automatically traced via log_llm() (FR-011). Requires the
    `pydantic-ai` extra."""

    def wrap(agent):
        model = getattr(agent, "model", None) or "unknown"
        return wrap_method(
            agent,
            "run_sync",
            provider="pydanticai",
            span_name="pydanticai.run_sync",
            model_of=lambda *a, **kw: str(model),
            usage_of=_usage_of,
        )

    return wrap
