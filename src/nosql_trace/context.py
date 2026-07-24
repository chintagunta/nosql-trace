import contextvars

_current_trace_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "nosql_trace_trace_id", default=None
)
_span_stack: contextvars.ContextVar[tuple[str, ...]] = contextvars.ContextVar(
    "nosql_trace_span_stack", default=()
)
_session_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "nosql_trace_session_id", default=None
)
_user_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "nosql_trace_user_id", default=None
)
_tenant_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "nosql_trace_tenant_id", default=None
)
_workflow_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "nosql_trace_workflow_id", default=None
)


def get_trace_id() -> str | None:
    return _current_trace_id.get()


def set_trace_id(trace_id: str | None):
    return _current_trace_id.set(trace_id)


def reset_trace_id(token) -> None:
    _current_trace_id.reset(token)


def get_session_id() -> str | None:
    return _session_id.get()


def set_session_id(value: str | None):
    return _session_id.set(value)


def reset_session_id(token) -> None:
    _session_id.reset(token)


def get_user_id() -> str | None:
    return _user_id.get()


def set_user_id(value: str | None):
    return _user_id.set(value)


def reset_user_id(token) -> None:
    _user_id.reset(token)


def get_tenant_id() -> str | None:
    return _tenant_id.get()


def set_tenant_id(value: str | None):
    return _tenant_id.set(value)


def reset_tenant_id(token) -> None:
    _tenant_id.reset(token)


def get_workflow_id() -> str | None:
    return _workflow_id.get()


def set_workflow_id(value: str | None):
    return _workflow_id.set(value)


def reset_workflow_id(token) -> None:
    _workflow_id.reset(token)


def current_span_id() -> str | None:
    stack = _span_stack.get()
    return stack[-1] if stack else None


def push_span(span_id: str):
    stack = _span_stack.get()
    return _span_stack.set(stack + (span_id,))


def pop_span(token) -> None:
    _span_stack.reset(token)
