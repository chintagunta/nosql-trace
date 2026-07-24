import functools
import time
from contextlib import contextmanager
from typing import Any

from nosql_trace import context
from nosql_trace.config import get_runtime
from nosql_trace.errors import ConfigurationError
from nosql_trace.models import EventKind, LLMUsage, LogEvent, utcnow
from nosql_trace.serialization import generate_ulid, sanitize_event


@contextmanager
def trace(
    *,
    session_id: str | None = None,
    user_id: str | None = None,
    tenant_id: str | None = None,
    workflow_id: str | None = None,
    trace_id: str | None = None,
):
    """Sets identity fields (and trace_id, generating one if not supplied)
    for every log_event()/span()/log_llm() call made within the `with`
    block, propagated via contextvars the same way trace_id already is."""
    effective_trace_id = trace_id if trace_id is not None else generate_ulid()
    trace_token = context.set_trace_id(effective_trace_id)
    session_token = context.set_session_id(session_id)
    user_token = context.set_user_id(user_id)
    tenant_token = context.set_tenant_id(tenant_id)
    workflow_token = context.set_workflow_id(workflow_id)
    try:
        yield effective_trace_id
    finally:
        context.reset_trace_id(trace_token)
        context.reset_session_id(session_token)
        context.reset_user_id(user_token)
        context.reset_tenant_id(tenant_token)
        context.reset_workflow_id(workflow_token)


def _build_and_push_event(
    kind: EventKind | str,
    name: str,
    *,
    trace_id: str | None,
    span_id: str | None,
    parent_span_id: str | None,
    session_id: str | None,
    user_id: str | None,
    tenant_id: str | None,
    workflow_id: str | None,
    input: dict[str, Any] | None,
    output: dict[str, Any] | None,
    metadata: dict[str, Any] | None,
    duration_ms: float | None,
    status: str,
    error: str | None,
    llm_usage: LLMUsage | None,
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
            session_id=session_id if session_id is not None else context.get_session_id(),
            user_id=user_id if user_id is not None else context.get_user_id(),
            tenant_id=tenant_id if tenant_id is not None else context.get_tenant_id(),
            workflow_id=workflow_id if workflow_id is not None else context.get_workflow_id(),
            input=input,
            output=output,
            metadata=metadata or {},
            duration_ms=duration_ms,
            status=status,
            error=error,
            llm_usage=llm_usage,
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


def log_event(
    kind: EventKind | str,
    name: str,
    *,
    trace_id: str | None = None,
    span_id: str | None = None,
    parent_span_id: str | None = None,
    session_id: str | None = None,
    user_id: str | None = None,
    tenant_id: str | None = None,
    workflow_id: str | None = None,
    input: dict[str, Any] | None = None,
    output: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
    duration_ms: float | None = None,
    status: str = "ok",
    error: str | None = None,
) -> str:
    return _build_and_push_event(
        kind,
        name,
        trace_id=trace_id,
        span_id=span_id,
        parent_span_id=parent_span_id,
        session_id=session_id,
        user_id=user_id,
        tenant_id=tenant_id,
        workflow_id=workflow_id,
        input=input,
        output=output,
        metadata=metadata,
        duration_ms=duration_ms,
        status=status,
        error=error,
        llm_usage=None,
    )


def log_llm(
    model: str,
    provider: str,
    *,
    prompt_tokens: int | None = None,
    completion_tokens: int | None = None,
    total_tokens: int | None = None,
    latency: float | None = None,
    cost: float | dict[str, float] | None = None,
    input: dict[str, Any] | None = None,
    output: dict[str, Any] | None = None,
    trace_id: str | None = None,
    span_id: str | None = None,
    parent_span_id: str | None = None,
    session_id: str | None = None,
    user_id: str | None = None,
    tenant_id: str | None = None,
    workflow_id: str | None = None,
    metadata: dict[str, Any] | None = None,
    duration_ms: float | None = None,
    status: str = "ok",
    error: str | None = None,
) -> str:
    """Records an LLM_CALL event with a protected LLMUsage sub-schema that
    the existing size-guardrail truncation never touches (FR-004/FR-005)."""
    usage = LLMUsage(
        model=model,
        provider=provider,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        latency=latency,
        cost=cost,
    )
    return _build_and_push_event(
        EventKind.LLM_CALL,
        name=model,
        trace_id=trace_id,
        span_id=span_id,
        parent_span_id=parent_span_id,
        session_id=session_id,
        user_id=user_id,
        tenant_id=tenant_id,
        workflow_id=workflow_id,
        input=input,
        output=output,
        metadata=metadata,
        duration_ms=duration_ms,
        status=status,
        error=error,
        llm_usage=usage,
    )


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


def trace_health() -> dict[str, Any]:
    """Read-only operational snapshot (FR-007): pending/failed/retry counts,
    dead-letter count, buffer size, and age of the oldest unflushed event."""
    runtime = get_runtime()
    if runtime.buffer is None or runtime.worker is None:
        return {
            "pending": 0,
            "failed": 0,
            "retries": 0,
            "dead_lettered": 0,
            "buffer_size_bytes": 0,
            "oldest_event_age_s": None,
        }
    metrics = runtime.worker._metrics.snapshot()
    return {
        "pending": runtime.buffer.size(),
        "failed": metrics["failed"],
        "retries": metrics["failed"],  # ponytail: Metrics has no separate retry counter yet; same as failed
        "dead_lettered": runtime.buffer.dead_letter_count(),
        "buffer_size_bytes": runtime.buffer.size(),
        "oldest_event_age_s": runtime.buffer.oldest_pending_age_s(),
    }


def replay() -> int:
    """Requeues and redelivers all dead-lettered events, reusing the same
    dedup-by-event-id delivery path as normal flushing (FR-008)."""
    runtime = get_runtime()
    if runtime.buffer is None or runtime.worker is None:
        return 0
    requeued = runtime.buffer.requeue_dead_letters()
    if requeued:
        runtime.worker.flush_now()
    return requeued


def replay_errors() -> int:
    """Same as replay(), scoped to dead-lettered events classified as
    permanent (non-transient) failures (FR-009)."""
    runtime = get_runtime()
    if runtime.buffer is None or runtime.worker is None:
        return 0
    requeued = runtime.buffer.requeue_dead_letters(only_errors=True)
    if requeued:
        runtime.worker.flush_now()
    return requeued


def export_dead_letters() -> list[dict[str, Any]]:
    """Returns dead-lettered records without removing them (FR-010)."""
    runtime = get_runtime()
    if runtime.buffer is None:
        return []
    return runtime.buffer.dead_letter_snapshot()
