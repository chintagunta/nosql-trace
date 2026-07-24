import sys
import types

import pytest


@pytest.fixture
def fake_otel(monkeypatch):
    class _FakeSpanContext:
        def __init__(self, trace_id, span_id, is_valid=True):
            self.trace_id = trace_id
            self.span_id = span_id
            self.is_valid = is_valid

    class _FakeSpan:
        def __init__(self, ctx):
            self._ctx = ctx

        def get_span_context(self):
            return self._ctx

    holder = {"span": _FakeSpan(_FakeSpanContext(0, 0, is_valid=False))}

    def get_current_span():
        return holder["span"]

    fake_trace_module = types.ModuleType("opentelemetry.trace")
    fake_trace_module.get_current_span = get_current_span
    fake_otel_module = types.ModuleType("opentelemetry")
    fake_otel_module.trace = fake_trace_module

    monkeypatch.setitem(sys.modules, "opentelemetry", fake_otel_module)
    monkeypatch.setitem(sys.modules, "opentelemetry.trace", fake_trace_module)

    from nosql_trace._internal import otel as otel_module

    otel_module.reset_import_cache()

    return holder, _FakeSpan, _FakeSpanContext


def test_active_recording_span_supplies_defaults(fake_otel):
    holder, FakeSpan, FakeSpanContext = fake_otel
    holder["span"] = FakeSpan(FakeSpanContext(trace_id=0x1234, span_id=0x5678, is_valid=True))

    from nosql_trace._internal.otel import get_otel_defaults

    trace_id, span_id = get_otel_defaults()
    assert trace_id == format(0x1234, "032x")
    assert span_id == format(0x5678, "016x")


def test_no_active_span_returns_none(fake_otel):
    from nosql_trace._internal.otel import get_otel_defaults

    trace_id, span_id = get_otel_defaults()
    assert trace_id is None
    assert span_id is None


def test_absent_package_is_a_noop(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name.startswith("opentelemetry"):
            raise ImportError("no otel installed")
        return real_import(name, *args, **kwargs)

    monkeypatch.delitem(sys.modules, "opentelemetry", raising=False)
    monkeypatch.delitem(sys.modules, "opentelemetry.trace", raising=False)
    monkeypatch.setattr(builtins, "__import__", fake_import)

    from nosql_trace._internal import otel as otel_module

    otel_module.reset_import_cache()
    trace_id, span_id = otel_module.get_otel_defaults()
    assert trace_id is None
    assert span_id is None
