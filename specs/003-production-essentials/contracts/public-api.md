# Public API Contract Update: Production Essentials

This extends `specs/002-multi-backend-sinks/contracts/public-api.md`.
`configure()`'s signature is unchanged by this feature. `log_event()`,
`span()`, `traced()`, `flush()` gain new optional identity kwargs but
remain backward compatible — every existing call site keeps working
unmodified.

```python
def trace(
    *,
    session_id: str | None = None,
    user_id: str | None = None,
    tenant_id: str | None = None,
    workflow_id: str | None = None,
    trace_id: str | None = None,
):
    """Context manager. Sets identity fields (and trace_id, generating one
    if not supplied) for every log_event()/span()/log_llm() call made
    within the `with` block, the same way trace_id already propagates
    implicitly today. (FR-001)"""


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
    input: dict | None = None,
    output: dict | None = None,
    metadata: dict | None = None,
    duration_ms: float | None = None,
    status: str = "ok",
    error: str | None = None,
) -> str:
    """Unchanged except new identity kwargs, each falling back to the
    ambient trace() context value (if any), then None."""


def log_llm(
    model: str,
    provider: str,
    *,
    prompt_tokens: int | None = None,
    completion_tokens: int | None = None,
    total_tokens: int | None = None,
    latency: float | None = None,
    cost: float | dict[str, float] | None = None,
    input: dict | None = None,
    output: dict | None = None,
    **kwargs,  # trace_id/span_id/session_id/etc., same as log_event()
) -> str:
    """Records an LLM_CALL event with a protected LLMUsage sub-schema.
    token/cost/model/provider/latency are never truncated by the size
    guardrail, unlike input/output. (FR-004, FR-005, FR-006)"""


def trace_health() -> dict:
    """Returns {"pending": int, "failed": int, "retries": int,
    "dead_lettered": int, "buffer_size_bytes": int,
    "oldest_event_age_s": float | None}. Read-only, safe to call anytime.
    (FR-007)"""


def replay() -> int:
    """Re-attempts delivery of all dead-lettered events by requeueing them
    and forcing an immediate flush; returns the number of events requeued.
    Uses the same dedup-by-event-id delivery path as normal flushing, so
    events that already landed are not duplicated. (FR-008)"""


def replay_errors() -> int:
    """Same as replay(), scoped to the subset of dead-lettered events
    classified as errors by the existing internal error classification.
    (FR-009)"""


def export_dead_letters() -> list[dict]:
    """Returns dead-lettered records (event fields + failure reason)
    without removing them from the dead-letter store. (FR-010)"""
```

## SDK auto-instrumentation (new, separately importable — not part of the
top-level `nosql_trace` package import)

```python
# from nosql_trace.integrations.openai import trace_openai
# from nosql_trace.integrations.anthropic import trace_anthropic
# from nosql_trace.integrations.langchain import trace_langchain
# from nosql_trace.integrations.crewai import trace_crewai
# from nosql_trace.integrations.agno import trace_agno
# from nosql_trace.integrations.llamaindex import trace_llamaindex
# from nosql_trace.integrations.pydanticai import trace_pydanticai

def trace_openai():
    """Decorator/wrapper factory. Requires `pip install nosql_trace[openai]`;
    raises ConfigurationError naming the extra if openai isn't installed.
    Records an LLM_CALL event via log_llm() for each wrapped call, without
    any manual log_event()/log_llm() call at the call site. The wrapped
    call's return value and exceptions are passed through unchanged.
    (FR-011, FR-012, FR-013, FR-014, FR-015)"""
```

(`trace_anthropic()`, `trace_langchain()`, `trace_crewai()`,
`trace_agno()`, `trace_llamaindex()`, `trace_pydanticai()` share the same
contract shape, each gated by its own extra.)

## Behavioral guarantees (contract, not just signature)

1. **Identity fields are opt-in and backward compatible** (FR-001, FR-002):
   omitting `trace()`/identity kwargs entirely produces events identical in
   shape to today's, with the new fields simply absent/null.
2. **Cost/token data survives truncation** (FR-005, FR-006): whenever
   `input`/`output` are truncated by the existing size guardrail, every
   field under `llm_usage` is still present, complete, and untruncated in
   the delivered record.
3. **Health/replay never require internal module access** (FR-007–FR-010):
   an operator can fully diagnose and recover from delivery failures using
   only `trace_health()`, `replay()`, `replay_errors()`, and
   `export_dead_letters()`.
4. **Base install has zero new runtime dependencies** (FR-012): `import
   nosql_trace` and any of its existing public functions work with only
   `pymongo`/`boto3` installed, exactly as before this feature; none of the
   seven SDK integrations are imported as a side effect of importing the
   base package.
5. **Missing extra fails loud and clear, not with an opaque ImportError**
   (FR-013): attempting to use a `trace_<sdk>()` without its extra
   installed raises `ConfigurationError` naming the specific `pip install`
   command needed.
6. **Wrapped calls fail exactly as they would unwrapped** (FR-014):
   applying any `trace_<sdk>()` decorator changes only what gets recorded,
   never the wrapped call's return value or raised exceptions.

## Out of scope for this contract

- `configure_from_env()`, sampling, multi-sink fan-out, OpenTelemetry/OTLP
  export, async support, a trace viewer, and any search/query API (spec.md
  Assumptions) — all remain out of scope for this feature.
