from nosql_trace.integrations._common import require_extra, wrap_method

require_extra("crewai")


def _usage_of(response) -> dict:
    usage = getattr(response, "token_usage", None)
    if usage is None:
        return {}
    get = usage.get if isinstance(usage, dict) else lambda k, default=None: getattr(usage, k, default)
    return {
        "prompt_tokens": get("prompt_tokens"),
        "completion_tokens": get("completion_tokens"),
        "total_tokens": get("total_tokens"),
    }


def trace_crewai():
    """Wraps a CrewAI `Crew`'s `kickoff()` method so each run is
    automatically traced via log_llm() (FR-011). Requires the `crewai`
    extra."""

    def wrap(crew):
        model = getattr(crew, "model", None) or "unknown"
        return wrap_method(
            crew,
            "kickoff",
            provider="crewai",
            span_name="crewai.kickoff",
            model_of=lambda *a, **kw: model,
            usage_of=_usage_of,
        )

    return wrap
