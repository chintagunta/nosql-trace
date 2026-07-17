import contextvars

_current_trace_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "nosql_trace_trace_id", default=None
)
_span_stack: contextvars.ContextVar[tuple[str, ...]] = contextvars.ContextVar(
    "nosql_trace_span_stack", default=()
)


def get_trace_id() -> str | None:
    return _current_trace_id.get()


def set_trace_id(trace_id: str | None):
    return _current_trace_id.set(trace_id)


def reset_trace_id(token) -> None:
    _current_trace_id.reset(token)


def current_span_id() -> str | None:
    stack = _span_stack.get()
    return stack[-1] if stack else None


def push_span(span_id: str):
    stack = _span_stack.get()
    return _span_stack.set(stack + (span_id,))


def pop_span(token) -> None:
    _span_stack.reset(token)
