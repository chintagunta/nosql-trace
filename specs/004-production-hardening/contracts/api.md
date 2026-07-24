# Public API Contract Changes: Production Hardening

## Unchanged signatures (behavior fixed)

- `flush(timeout: float = 5.0) -> None` — never sleeps in caller thread;
  returns when buffer drained or timeout elapsed (FR-005).
- `trace_health() -> dict` — same keys; `buffer_size_bytes` now bytes,
  `retries` now a real counter (FR-007).
- `log_event()/log_llm()/span()/trace()/traced()` — unchanged signatures;
  now sample-aware (FR-012), redaction-aware (FR-013), OTel-aware (FR-015),
  fork-safe (FR-004), memory-only hot path (FR-011).

## New module-level functions

```python
def get_trace(trace_id: str) -> list[dict]:
    """All events for a trace, ts-ascending. Empty list if unconfigured."""

def list_traces(*, tenant_id: str | None = None, session_id: str | None = None,
                limit: int = 100) -> list[dict]:
    """Distinct recent trace summaries filtered by identity fields."""
```

## New Config fields

`sample_rate`, `redact_callback`, `commit_batch_size`, `commit_interval_s`,
`durable_push` — see data-model.md. Invalid `sample_rate` (outside [0,1])
raises `ConfigurationError`.

## Logging contract

Logger name `nosql_trace`, `NullHandler` attached. No payload contents at
any level. Connection-string userinfo never appears in any log record,
error reason, or export (FR-014).

## Backend contracts

- `SinkBackend` protocol gains optional `read_trace(trace_id)` and
  `list_traces(...)`; sinks without them make `get_trace`/`list_traces`
  return `[]` with a WARNING log.
- Dynamo items gain `expires_at` (epoch seconds) iff `ttl_seconds` set.

## Packaging

- `src/nosql_trace/py.typed` shipped in wheel (FR-017).

## Compatibility

All changes backward-compatible: no removed/renamed public names, all new
Config fields defaulted. Behavior change worth release-noting:
`durable_push=False` default means a hard crash may lose the last
≤`commit_batch_size` staged events (previous versions: 0). Set
`durable_push=True` to retain the old guarantee.
