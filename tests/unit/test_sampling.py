import pytest

from nosql_trace.config import Config
from nosql_trace.errors import ConfigurationError


def test_sample_rate_validation_rejects_outside_0_1():
    with pytest.raises(ConfigurationError):
        Config(backend="mongodb", mongo_uri="mongodb://localhost", db_name="d", sample_rate=1.5)
    with pytest.raises(ConfigurationError):
        Config(backend="mongodb", mongo_uri="mongodb://localhost", db_name="d", sample_rate=-0.1)


def test_sample_rate_boundary_values_are_valid():
    Config(backend="mongodb", mongo_uri="mongodb://localhost", db_name="d", sample_rate=0.0)
    Config(backend="mongodb", mongo_uri="mongodb://localhost", db_name="d", sample_rate=1.0)


def test_sampling_decision_is_deterministic_per_trace_id():
    from nosql_trace.api import _is_sampled_in

    trace_id = "01ARZ3NDEKTSV4RRFFQ69G5FAV"
    first = _is_sampled_in(trace_id, 0.5)
    second = _is_sampled_in(trace_id, 0.5)
    assert first == second


def test_sample_rate_1_always_keeps_and_0_always_drops():
    from nosql_trace.api import _is_sampled_in

    for trace_id in ["A" * 26, "0" * 26, "ZZZZZZZZZZZZZZZZZZZZZZZZZZ"]:
        assert _is_sampled_in(trace_id, 1.0) is True
        assert _is_sampled_in(trace_id, 0.0) is False


def test_all_or_nothing_per_trace_no_per_event_flip():
    from nosql_trace.api import _is_sampled_in

    trace_id = "01ARZ3NDEKTSV4RRFFQ69G5FAV"
    decisions = {_is_sampled_in(trace_id, 0.5) for _ in range(50)}
    assert len(decisions) == 1
