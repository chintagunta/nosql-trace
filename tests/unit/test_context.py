from nosql_trace import context


def test_span_stack_push_pop():
    assert context.current_span_id() is None
    token = context.push_span("span-1")
    assert context.current_span_id() == "span-1"
    inner_token = context.push_span("span-2")
    assert context.current_span_id() == "span-2"
    context.pop_span(inner_token)
    assert context.current_span_id() == "span-1"
    context.pop_span(token)
    assert context.current_span_id() is None


def test_trace_id_set_and_reset():
    assert context.get_trace_id() is None
    token = context.set_trace_id("trace-1")
    assert context.get_trace_id() == "trace-1"
    context.reset_trace_id(token)
    assert context.get_trace_id() is None
