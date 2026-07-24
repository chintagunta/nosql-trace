from nosql_trace.integrations._common import require_extra, wrap_method

require_extra("langchain", "langchain_core")


def _usage_of(response) -> dict:
    usage = getattr(response, "usage_metadata", None)
    if usage is None and hasattr(response, "response_metadata"):
        usage = getattr(response, "response_metadata", {}).get("token_usage")
    if not usage:
        return {}
    get = usage.get if isinstance(usage, dict) else lambda k, default=None: getattr(usage, k, default)
    return {
        "prompt_tokens": get("prompt_tokens") or get("input_tokens"),
        "completion_tokens": get("completion_tokens") or get("output_tokens"),
        "total_tokens": get("total_tokens"),
    }


def trace_langchain():
    """Wraps a LangChain Runnable's `invoke()` method so each call is
    automatically traced via log_llm() (FR-011). Requires the `langchain`
    extra (`langchain-core`)."""

    def wrap(runnable):
        model = getattr(runnable, "model", None) or getattr(runnable, "model_name", None) or "unknown"
        return wrap_method(
            runnable,
            "invoke",
            provider="langchain",
            span_name="langchain.invoke",
            model_of=lambda *a, **kw: model,
            usage_of=_usage_of,
        )

    return wrap
