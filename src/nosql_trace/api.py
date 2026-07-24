import functools
import hashlib
import logging
import os
import time
from contextlib import contextmanager
from typing import Any

from nosql_trace import context
from nosql_trace._internal.otel import get_otel_defaults
from nosql_trace.config import _reinit_after_fork, get_runtime
from nosql_trace.errors import ConfigurationError
from nosql_trace.models import EventKind, LLMUsage, LogEvent, utcnow
from nosql_trace.serialization import generate_ulid, sanitize_event

_logger = logging.getLogger("nosql_trace")


def _is_sampled_in(trace_id: str, sample_rate: float) -> bool:
    """Deterministic per-trace keep/drop decision so every process agrees
    without coordination (FR-012, research R10). Uses a SHA-1 digest of the
    trace_id rather than research R10's literal
    int(trace_id[-8:], 32)-on-Crockford-text formula: ULIDs use the
    Crockford alphabet (includes W/X/Y/Z, excludes I/L/O/U), which is not
    Python's base-32 digit alphabet (0-9, a-v) -- parsing a Crockford string
    with int(s, 32) raises ValueError for any of those letters."""
    if sample_rate >= 1.0:
        return True
    if sample_rate <= 0.0:
        return False
    digest = hashlib.sha1(trace_id.encode("utf-8")).hexdigest()
    bucket = int(digest[-8:], 16) % 10_000
    return bucket < sample_rate * 10_000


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
        if runtime.pid is not None and runtime.pid != os.getpid():
            _reinit_after_fork()
        effective_trace_id = trace_id if trace_id is not None else context.get_trace_id()
        effective_parent_span_id = (
            parent_span_id if parent_span_id is not None else context.current_span_id()
        )
        if effective_trace_id is None:
            otel_trace_id, otel_parent_span_id = get_otel_defaults()
            effective_trace_id = otel_trace_id
            if effective_parent_span_id is None:
                effective_parent_span_id = otel_parent_span_id
        if (
            runtime.config is not None
            and runtime.config.sample_rate < 1.0
            and effective_trace_id is not None
            and not _is_sampled_in(effective_trace_id, runtime.config.sample_rate)
        ):
            return event_id
        event = LogEvent(
            id=event_id,
            ts=utcnow(),
            kind=kind,
            name=name,
            trace_id=effective_trace_id,
            span_id=span_id,
            parent_span_id=effective_parent_span_id,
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
        if runtime.config is not None and runtime.config.redact_callback is not None:
            event = runtime.config.redact_callback(event)
            if event is None:
                return event_id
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
    """Records one event to the local durable buffer.

    Validates and buffers the event with a single local SQLite write (or a
    memory-only append when ``durable_push=False``, the default) — never a
    network round-trip on the calling thread. Any identity/trace fields
    left as ``None`` are filled from the ambient ``trace()``/``span()``
    context if one is active. Failures are swallowed unless
    ``fail_silently=False`` was passed to :func:`nosql_trace.configure`.

    Args:
        kind: Event category (``EventKind.LLM_CALL``/``TOOL_CALL``/
            ``AGENT_STEP``/``CUSTOM``, or the equivalent string value).
        name: Human-readable event name (e.g. a tool or model name).
        trace_id: Overrides the ambient trace id for this event only.
        span_id: This event's own span id, if it represents a span.
        parent_span_id: Overrides the ambient parent span id.
        session_id: Overrides the ambient session id.
        user_id: Overrides the ambient user id.
        tenant_id: Overrides the ambient tenant id.
        workflow_id: Overrides the ambient workflow id.
        input: Arbitrary JSON-serializable input payload.
        output: Arbitrary JSON-serializable output payload.
        metadata: Arbitrary JSON-serializable metadata.
        duration_ms: How long the recorded operation took, in milliseconds.
        status: ``"ok"`` or ``"error"``.
        error: Error message, when ``status="error"``.

    Returns:
        The generated ULID event id.
    """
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
    """Context manager that records exactly one event on exit.

    Generates a new ``span_id``, links it to the ambient ``parent_span_id``
    (if any), and logs one event when the ``with`` block exits — with
    ``duration_ms`` measured automatically and ``status``/``error`` derived
    from whether the block raised. Anything logged inside the block via
    :func:`log_event`/:func:`log_llm` inherits this span's id as its parent.

    Args:
        name: Event name for the span's own recorded event.
        kind: Event kind for the span's own recorded event.
        trace_id: Trace id to use for this span; if omitted, uses the
            ambient trace id or generates one if none is active.
        **metadata: Stored as the recorded event's ``metadata``.

    Yields:
        The generated ``span_id``.
    """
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
    """Decorator form of :func:`span`.

    Wraps the decorated function so every call runs inside a
    :func:`span` block, recording one event named after the function
    (or ``name``, if given) with the call's duration and outcome.

    Args:
        name: Event name for the span; defaults to the wrapped function's
            ``__qualname__`` if omitted.

    Returns:
        A decorator that wraps the target function.
    """

    def decorator(func):
        span_name = name or func.__qualname__

        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            with span(span_name):
                return func(*args, **kwargs)

        return wrapper

    return decorator


def flush(timeout: float = 5.0) -> None:
    """Blocks until the local buffer is drained or ``timeout`` elapses.

    Signals the background flush worker to drain everything currently
    buffered and waits for it, rather than looping on the caller thread —
    a failing sink's retry backoff never blocks this call past ``timeout``
    (FR-005). No-op if :func:`nosql_trace.configure` hasn't been called.

    Args:
        timeout: Maximum time to wait, in seconds.
    """
    runtime = get_runtime()
    if runtime.worker is None:
        return
    runtime.worker.flush_now(timeout=timeout)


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
        "retries": metrics["retries"],
        "dead_lettered": runtime.buffer.dead_letter_count(),
        "buffer_size_bytes": runtime.buffer.file_size_bytes(),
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


def get_trace(trace_id: str) -> list[dict[str, Any]]:
    """All events for a trace, ts-ascending (FR-016). Empty list if
    unconfigured or the sink doesn't implement read_trace()."""
    runtime = get_runtime()
    if runtime.sink is None or not hasattr(runtime.sink, "read_trace"):
        if runtime.sink is not None:
            _logger.warning("nosql_trace: configured sink has no read_trace(); get_trace() returns []")
        return []
    return runtime.sink.read_trace(trace_id)


def list_traces(
    *, tenant_id: str | None = None, session_id: str | None = None, limit: int = 100
) -> list[dict[str, Any]]:
    """Distinct recent trace summaries filtered by identity fields
    (FR-016). Empty list if unconfigured or the sink doesn't implement
    list_traces()."""
    runtime = get_runtime()
    if runtime.sink is None or not hasattr(runtime.sink, "list_traces"):
        if runtime.sink is not None:
            _logger.warning("nosql_trace: configured sink has no list_traces(); list_traces() returns []")
        return []
    return runtime.sink.list_traces(tenant_id=tenant_id, session_id=session_id, limit=limit)
