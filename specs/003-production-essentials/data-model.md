# Phase 1 Data Model: Production Essentials

## LogEvent (extended)

New fields on the existing `LogEvent` dataclass (`models.py`), all optional
so existing callers are unaffected:

| Field | Type | Default | Notes |
|---|---|---|---|
| `session_id` | `str \| None` | `None` | First-class identity field (FR-001). |
| `user_id` | `str \| None` | `None` | First-class identity field (FR-001). |
| `tenant_id` | `str \| None` | `None` | First-class identity field (FR-001); indexed partition key for Mongo compound index / Dynamo GSI (FR-003). |
| `workflow_id` | `str \| None` | `None` | First-class identity field (FR-001). |
| `llm_usage` | `LLMUsage \| None` | `None` | Structured, truncation-exempt usage sub-schema (FR-004/FR-005), populated by `log_llm()`. |

`to_mongo_doc()` gains the four identity fields and `llm_usage` (as a
nested dict via `asdict(self.llm_usage)` when set) at the top level of the
returned doc, alongside existing fields. `DynamoSink._to_dynamo_item()`
needs no code change beyond what `to_mongo_doc()` already produces — it
already round-trips arbitrary nested dict fields through `_floats_to_decimal`.

## LLMUsage (new)

```python
@dataclass
class LLMUsage:
    model: str
    provider: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    latency: float | None = None
    cost: float | dict[str, float] | None = None
```

- `model`/`provider` are the only required fields (FR-004); everything
  else is optional so a caller without cost/latency data can still call
  `log_llm()`.
- `cost` accepts either a single number or a small dict (e.g.
  `{"input": 0.001, "output": 0.004}`) per the roadmap's proposed shape —
  stored as-is, no computation performed on it (spec Assumptions).
- Never touched by `sanitize_event()`'s truncation loop (research.md).

## Identity context propagation

New contextvars in `context.py`, mirroring the existing `_current_trace_id`
pattern: `_session_id`, `_user_id`, `_tenant_id`, `_workflow_id`, each with
`get_*`/`set_*`/`reset_*` functions. A new `trace()` context manager in
`api.py` sets all four (plus `trace_id`, reusing the existing
`context.set_trace_id`) for the duration of the `with` block; nested
`span()`/`log_event()` calls read them the same way they already read
`trace_id` today, with explicit kwargs (if passed) taking precedence over
context values.

## Sink indexing (per-backend)

| Backend | Mechanism | Notes |
|---|---|---|
| MongoDB | `create_index([("tenant_id", 1), ("session_id", 1), ("ts", 1)])` added to `ensure_indexes()`'s existing tolerant `index_specs` list | Same tolerant-of-unsupported-options pattern already used for Mongo-flavor compatibility (002). |
| DynamoDB | `update_table` adding a GSI (partition key `tenant_id`, sort key `session_id`) in `ensure_indexes()`, tolerating `ResourceInUseException` | GSI creation is asynchronous; the index is not immediately queryable after `configure()` returns (documented behavior, not a defect — see research.md). |

## Dead-letter / health surface (wraps existing storage, no new tables)

| Concept | Backing state | New accessor |
|---|---|---|
| Pending count | `pending_logs` table (`SQLiteBuffer.size()`, unchanged) | Reused as-is. |
| Failed / retried counts | `Metrics` counters (`_internal/metrics.py`, unchanged) | Reused as-is via `Metrics.snapshot()`. |
| Oldest unflushed event age | `pending_logs.created_at` (existing column) | New `SQLiteBuffer.oldest_pending_age_s()`. |
| Dead-lettered records | `dead_letter` table (existing, unchanged schema) | New `SQLiteBuffer.dead_letter_snapshot()` (read-only) and `SQLiteBuffer.requeue_dead_letters(ids=None, *, only_errors=False)` (mutating: moves rows back to `pending_logs`, resets `attempts` to 0). |

`trace_health()`, `replay()`, `replay_errors()`, and
`export_dead_letters()` in `api.py` are thin functions composing these
existing/new `Metrics`/`SQLiteBuffer` accessors — no new persisted state.

## SDK integrations (new subpackage, no shared data model beyond `log_llm()`)

`integrations/{openai,anthropic,langchain,crewai,agno,llamaindex,
pydanticai}.py` — each module's `trace_<sdk>()` produces ordinary
`LogEvent`s via the existing `span()` + `log_llm()` primitives; no new
entity is introduced. See research.md for the wrapping approach and
plan.md's Project Structure for file layout.
