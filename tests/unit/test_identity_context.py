from nosql_trace import api, context


def test_identity_contextvars_get_set_reset():
    for get, set_, reset in (
        (context.get_session_id, context.set_session_id, context.reset_session_id),
        (context.get_user_id, context.set_user_id, context.reset_user_id),
        (context.get_tenant_id, context.set_tenant_id, context.reset_tenant_id),
        (context.get_workflow_id, context.set_workflow_id, context.reset_workflow_id),
    ):
        assert get() is None
        token = set_("value-1")
        assert get() == "value-1"
        reset(token)
        assert get() is None


def test_trace_sets_identity_fields_for_the_with_block():
    with api.trace(session_id="s-1", user_id="u-1", tenant_id="t-1", workflow_id="w-1") as trace_id:
        assert trace_id is not None
        assert context.get_session_id() == "s-1"
        assert context.get_user_id() == "u-1"
        assert context.get_tenant_id() == "t-1"
        assert context.get_workflow_id() == "w-1"
        assert context.get_trace_id() == trace_id
    assert context.get_session_id() is None
    assert context.get_user_id() is None
    assert context.get_tenant_id() is None
    assert context.get_workflow_id() is None


def test_trace_generates_trace_id_when_not_supplied():
    with api.trace(tenant_id="t-1") as trace_id:
        assert trace_id
        assert context.get_trace_id() == trace_id


def test_trace_accepts_explicit_trace_id():
    with api.trace(trace_id="fixed-trace-id"):
        assert context.get_trace_id() == "fixed-trace-id"


def test_trace_omits_identity_fields_left_unset():
    with api.trace(tenant_id="t-only"):
        assert context.get_tenant_id() == "t-only"
        assert context.get_session_id() is None
        assert context.get_user_id() is None
        assert context.get_workflow_id() is None
