# Phase 1 Data Model: agentlog

## LogEvent

Represents a single recorded occurrence in an agent's execution.
Implemented as a stdlib `dataclass` in `models.py` (not pydantic — see
research.md).

| Field | Type | Required | Notes |
|---|---|---|---|
| `id` | `str` | yes | ULID, generated at construction; mirrors Mongo `_id` |
| `ts` | `datetime` (UTC) | yes | set at creation |
| `kind` | `EventKind` | yes | `llm_call`, `tool_call`, `agent_step`, `custom` |
| `trace_id` | `str \| None` | no | auto-filled from context if not given |
| `span_id` | `str \| None` | no | set when produced by an active `span()` |
| `parent_span_id` | `str \| None` | no | auto-filled from context stack |
| `name` | `str` | yes | |
| `input` | `dict \| None` | no | subject to size guardrails (FR-011/012) |
| `output` | `dict \| None` | no | subject to size guardrails (FR-011/012) |
| `metadata` | `dict` | yes (default `{}`) | carries `_truncated`, `_original_bytes`, `_dropped` flags when guardrails trigger |
| `duration_ms` | `float \| None` | no | set automatically by `span()` |
| `status` | `"ok" \| "error"` | yes (default `"ok"`) | |
| `error` | `str \| None` | no | set when `status == "error"` |

**Validation rules** (enforced in `__post_init__`, raising `ValueError` only
during construction — never after the event has entered the buffer/delivery
path, per FR-014):
- `kind` must be a valid `EventKind` value.
- `status` must be `"ok"` or `"error"`.
- `name` must be non-empty.

**Relationships**: `trace_id` groups events into a **Trace**. `span_id` /
`parent_span_id` form a tree within a trace (a **Span** produces exactly one
`LogEvent` on completion, per spec).

## PendingLogRow (buffer-internal, SQLite)

Maps to the `pending_logs` table (spec Section 5.1) — not part of the public
API, internal to `buffer/sqlite_buffer.py`.

| Column | Type | Notes |
|---|---|---|
| `seq` | `INTEGER PRIMARY KEY AUTOINCREMENT` | authoritative FIFO order |
| `id` | `TEXT UNIQUE NOT NULL` | ULID, mirrors `LogEvent.id` |
| `payload` | `BLOB NOT NULL` | JSON-serialized `LogEvent` |
| `created_at` | `REAL NOT NULL` | unix timestamp |
| `attempts` | `INTEGER NOT NULL DEFAULT 0` | incremented by `requeue()` |

**State transitions**: `pending_logs` row → deleted on `ack()` (success) →
OR moved to `dead_letter` (same schema + `error_reason TEXT`) once
`attempts >= max_retries` or on a classified-permanent failure.

## Config

Stdlib `dataclass` in `config.py`, module-level singleton set by
`configure(**kwargs)`. Fields exactly as specified in spec Section 4
(`mongo_uri`, `db_name`, `collection_name`, buffer/flush/mongo/behavior
tuning knobs). No schema changes from the original spec — this is
configuration, not a validated wire format, so a plain dataclass with
defaults is sufficient without pydantic.

## DeliveryFailureRecord (conceptual)

Not a separate class — represented as a row in the SQLite `dead_letter`
table (see PendingLogRow) plus, once delivered, a Mongo document identical
to a normal `LogEvent` document (dead-letter is a local-only holding area;
nothing dead-lettered reaches Mongo by definition).
