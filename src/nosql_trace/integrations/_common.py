import functools
import importlib
import time
from typing import Any, Callable

from nosql_trace.api import log_llm, span
from nosql_trace.errors import ConfigurationError


def require_extra(sdk_name: str, module_name: str | None = None):
    """Imports the given SDK's top-level module, raising ConfigurationError
    naming the missing extra (FR-013) instead of letting an opaque
    ImportError propagate. Called at each integration module's import time,
    so `from nosql_trace.integrations.openai import trace_openai` fails
    loudly and immediately if `openai` isn't installed."""
    try:
        return importlib.import_module(module_name or sdk_name)
    except ImportError as exc:
        raise ConfigurationError(
            f"the {sdk_name!r} integration requires the {sdk_name!r} extra: "
            f"pip install nosql_trace[{sdk_name}]"
        ) from exc


def wrap_call(
    original: Callable,
    *,
    provider: str,
    span_name: str,
    model_of: Callable[..., str],
    usage_of: Callable[[Any], dict],
):
    """Wraps `original` so each call is recorded via log_llm() inside a
    span() (so parent/child span relationships compose with any
    surrounding manual span()/traced() usage, per research.md), passing the
    call's return value and exceptions through unchanged (FR-014).

    `model_of(*args, **kwargs)` extracts the model name for the call.
    `usage_of(response)` extracts a dict of token-usage kwargs for
    log_llm() from a successful response (returning {} if unavailable)."""

    @functools.wraps(original)
    def wrapper(*args, **kwargs):
        model = model_of(*args, **kwargs)
        start = time.perf_counter()
        with span(span_name):
            try:
                response = original(*args, **kwargs)
            except Exception as exc:
                log_llm(
                    model=model,
                    provider=provider,
                    latency=(time.perf_counter() - start) * 1000,
                    status="error",
                    error=str(exc),
                )
                raise
            usage = usage_of(response)
            log_llm(
                model=model,
                provider=provider,
                latency=(time.perf_counter() - start) * 1000,
                **usage,
            )
            return response

    return wrapper


def wrap_method(
    obj: Any,
    method_name: str,
    *,
    provider: str,
    span_name: str,
    model_of: Callable[..., str],
    usage_of: Callable[[Any], dict],
):
    """Convenience for frameworks without a uniform `client.x.create()`
    shape: wraps `obj.<method_name>` in place via wrap_call() and returns
    `obj`, for frameworks (LangChain, CrewAI, Agno, LlamaIndex, PydanticAI)
    whose narrowest integration point is a single method on an
    agent/runnable/query-engine object rather than an API client."""
    original = getattr(obj, method_name)
    setattr(
        obj,
        method_name,
        wrap_call(original, provider=provider, span_name=span_name, model_of=model_of, usage_of=usage_of),
    )
    return obj
