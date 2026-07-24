"""Soft-import OpenTelemetry context bridge (FR-015, research R12).

Isolated in its own module so the base import graph never touches
opentelemetry: importing nosql_trace with no extras installed must not
attempt to import this package.
"""

_otel_trace_module = None
_import_attempted = False


def reset_import_cache() -> None:
    """Test-only: forces the next get_otel_defaults() call to re-attempt
    the opentelemetry import instead of reusing a cached result."""
    global _otel_trace_module, _import_attempted
    _otel_trace_module = None
    _import_attempted = False


def _get_otel_trace_module():
    global _otel_trace_module, _import_attempted
    if not _import_attempted:
        _import_attempted = True
        try:
            import opentelemetry.trace as otel_trace

            _otel_trace_module = otel_trace
        except ImportError:
            _otel_trace_module = None
    return _otel_trace_module


def get_otel_defaults() -> tuple[str | None, str | None]:
    """Returns (trace_id, parent_span_id) hex strings from the current
    OpenTelemetry span, or (None, None) if opentelemetry isn't installed or
    there's no recording span."""
    otel_trace = _get_otel_trace_module()
    if otel_trace is None:
        return None, None
    try:
        span = otel_trace.get_current_span()
        ctx = span.get_span_context()
        if not ctx.is_valid:
            return None, None
        return format(ctx.trace_id, "032x"), format(ctx.span_id, "016x")
    except Exception:
        return None, None
