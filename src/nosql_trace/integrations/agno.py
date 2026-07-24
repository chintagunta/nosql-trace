from nosql_trace.integrations._common import require_extra, wrap_method

require_extra("agno")


def _usage_of(response) -> dict:
    usage = getattr(response, "metrics", None)
    if usage is None:
        return {}
    get = usage.get if isinstance(usage, dict) else lambda k, default=None: getattr(usage, k, default)
    return {
        "prompt_tokens": get("input_tokens"),
        "completion_tokens": get("output_tokens"),
        "total_tokens": get("total_tokens"),
    }


def trace_agno():
    """Wraps an Agno `Agent`'s `run()` method so each run is automatically
    traced via log_llm() (FR-011). Requires the `agno` extra."""

    def wrap(agent):
        model = getattr(agent, "model", None) or "unknown"
        model_name = getattr(model, "id", None) or getattr(model, "name", None) or str(model)
        return wrap_method(
            agent,
            "run",
            provider="agno",
            span_name="agno.run",
            model_of=lambda *a, **kw: model_name,
            usage_of=_usage_of,
        )

    return wrap
