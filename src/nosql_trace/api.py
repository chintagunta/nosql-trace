import functools
import time
from contextlib import contextmanager
from typing import Any

from nosql_trace import context
from nosql_trace.config import get_runtime
from nosql_trace.errors import ConfigurationError
from nosql_trace.models import EventKind, LogEvent, utcnow
from nosql_trace.serialization import generate_ulid, sanitize_event


def log_event(
    kind: EventKind | str,
    name: str,
    *,
    trace_id: str | None = None,
    span_id: str | None = None,
    parent_span_id: str | None = None,
    input: dict[str, Any] | None = None,
    output: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
    duration_ms: float | None = None,
    status: str = "ok",
    error: str | None = None,
) -> str:
    runtime = get_runtime()
    event_id = generate_ulid()
    try:
        event = LogEvent(
            id=event_id,
            ts=utcnow(),
            kind=kind,
            name=name,
            trace_id=trace_id if trace_id is not None else context.get_trace_id(),
            span_id=span_id,
            parent_span_id=parent_span_id if parent_span_id is not None else context.current_span_id(),
            input=input,
            output=output,
            metadata=metadata or {},
            duration_ms=duration_ms,
            status=status,
            error=error,
        )
        if runtime.config is not None:
            event = sanitize_event(event, runtime.config.max_field_bytes, runtime.config.max_doc_bytes)
        if runtime.buffer is not None:
            runtime.buffer.push(event)
    except Exception:
        fail_silently = runtime.config.fail_silently if runtime.config else True
        if not fail_silently:
            raise
    return event_id


@contextmanager
def span(name: str, kind: EventKind = EventKind.AGENT_STEP, trace_id: str | None = None, **metadata):
    trace_token = None
    effective_trace_id = trace_id if trace_id is not None else context.get_trace_id()
    if effective_trace_id is None:
        effective_trace_id = generate_ulid()
    if trace_id is not None or context.get_trace_id() is None:
        trace_token = context.set_trace_id(effective_trace_id)

    span_id = generate_ulid()
    parent_span_id = context.current_span_id()
    span_token = context.push_span(span_id)

    start = time.perf_counter()
    status = "ok"
    error_message: str | None = None
    try:
        yield span_id
    except Exception as exc:
        status = "error"
        error_message = str(exc)
        raise
    finally:
        duration_ms = (time.perf_counter() - start) * 1000
        context.pop_span(span_token)
        if trace_token is not None:
            context.reset_trace_id(trace_token)
        log_event(
            kind,
            name,
            trace_id=effective_trace_id,
            span_id=span_id,
            parent_span_id=parent_span_id,
            metadata=metadata,
            duration_ms=duration_ms,
            status=status,
            error=error_message,
        )


def traced(name: str | None = None):
    def decorator(func):
        span_name = name or func.__qualname__

        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            with span(span_name):
                return func(*args, **kwargs)

        return wrapper

    return decorator


def flush(timeout: float = 5.0) -> None:
    runtime = get_runtime()
    if runtime.worker is None:
        return
    deadline = time.time() + timeout
    while runtime.buffer.size() > 0 and time.time() < deadline:
        runtime.worker.flush_now()
