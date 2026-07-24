from nosql_trace.integrations._common import require_extra, wrap_method

require_extra("llama-index", "llama_index")


def _usage_of(response) -> dict:
    usage = getattr(response, "metadata", {}).get("usage") if hasattr(response, "metadata") else None
    if not usage:
        return {}
    get = usage.get if isinstance(usage, dict) else lambda k, default=None: getattr(usage, k, default)
    return {
        "prompt_tokens": get("prompt_tokens"),
        "completion_tokens": get("completion_tokens"),
        "total_tokens": get("total_tokens"),
    }


def trace_llamaindex():
    """Wraps a LlamaIndex query engine's `query()` method so each call is
    automatically traced via log_llm() (FR-011). Requires the
    `llama-index` extra."""

    def wrap(query_engine):
        return wrap_method(
            query_engine,
            "query",
            provider="llamaindex",
            span_name="llamaindex.query",
            model_of=lambda *a, **kw: "unknown",
            usage_of=_usage_of,
        )

    return wrap
