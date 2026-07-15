# Public API Contract: agentlog

This is a library, not a service — the "contract" is the importable Python
API surface in `agentlog/__init__.py`. Consumers depend on these names,
signatures, and behaviors staying stable across patch/minor versions.

```python
from agentlog import configure, log_event, span, traced, flush, EventKind

def configure(
    *,
    mongo_uri: str,
    db_name: str,
    collection_name: str = "agent_logs",
    buffer_path: str = "./.agentlog/buffer_{pid}.db",
    max_buffer_bytes: int = 512 * 1024 * 1024,
    max_field_bytes: int = 64 * 1024,
    max_doc_bytes: int = 512 * 1024,
    batch_size: int = 500,
    flush_interval_s: float = 2.0,
    max_retries: int = 8,
    backoff_base_s: float = 0.5,
    backoff_max_s: float = 60.0,
    write_concern: str | int = 1,
    insert_ordered: bool = False,
    connect_timeout_ms: int = 5000,
    server_selection_timeout_ms: int = 5000,
    fail_silently: bool = True,
    on_drop_callback: Callable[[LogEvent, str], None] | None = None,
) -> None:
    """Configure the module-level singleton, start the flush worker.
    Idempotent: calling again drains the previous worker and reconfigures.
    Raises on invalid configuration (e.g. missing mongo_uri) — this is the
    one call site allowed to raise; everything downstream (log_event, span,
    traced) honors fail_silently."""

def log_event(
    kind: EventKind | str,
    name: str,
    *,
    trace_id: str | None = None,
    input: dict | None = None,
    output: dict | None = None,
    metadata: dict | None = None,
    duration_ms: float | None = None,
    status: str = "ok",
    error: str | None = None,
) -> str:
    """Returns the generated event id. Never raises when
    config.fail_silently=True (default). Auto-fills trace_id/parent_span_id
    from the active context if not given."""

@contextmanager
def span(
    name: str,
    kind: EventKind = EventKind.AGENT_STEP,
    trace_id: str | None = None,
    **metadata,
):
    """On exit: logs one LogEvent with duration_ms and status derived from
    whether an exception propagated. Sets parent_span_id for anything
    logged inside the block via contextvars. Re-raises the original
    exception (does not swallow caller's own errors)."""

def traced(name: str | None = None):
    """Decorator form of span(). Defaults name to the wrapped function's
    __qualname__ if not given."""

def flush(timeout: float = 5.0) -> None:
    """Blocking manual flush of everything currently in the local buffer.
    Returns after timeout even if not fully drained (does not raise)."""
```

## Behavioral guarantees (contract, not just signature)

1. **No exceptions from the hot path**: `log_event()`, `span()` (except
   re-raising the wrapped block's own exception), and `traced()` never raise
   due to logging/delivery failures when `fail_silently=True` (default).
2. **At-least-once, dedupe-on-delivery**: an event may be delivered to Mongo
   more than once across retries, but never appears more than once in the
   collection (dedup via `_id` = event `id`).
3. **FIFO-ish delivery**: events are delivered in local `seq` order, not
   necessarily `ts` order (clock-independent ordering).
4. **Bounded caller latency**: no function in this contract performs
   network I/O on the calling thread.
5. **Size guardrails are silent**: oversized `input`/`output` are
   truncated/dropped per spec Section 3, never raised as an error to the
   caller — the fact is recorded in `metadata` on the stored event only.

## Out of scope for this contract

- Non-Mongo sinks (future work behind `SinkBackend`, not part of this
  version's public surface).
- Any CLI entry point (this is an embedded library; see plan.md Constitution
  Check for the CLI-Interface principle's N/A justification).
