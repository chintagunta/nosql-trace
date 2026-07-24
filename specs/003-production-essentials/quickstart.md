# Quickstart: Production Essentials

Validates the four user stories end-to-end against the local dev setup
(mongomock/moto, per 001/002's existing test conventions — no live
MongoDB/DynamoDB/AWS account required).

## Prerequisites

```bash
uv sync --group dev
```

## Story 1 — Identity-scoped tracing

```python
import nosql_trace as nt

nt.configure(backend="mongodb", mongo_uri="mongodb://localhost:27017", db_name="test")

with nt.trace(tenant_id="acme", user_id="u-42", session_id="s-1", workflow_id="research-agent"):
    nt.log_event("agent_step", "plan", metadata={"step": 1})

nt.flush()
```

**Expected outcome**: the stored document has top-level `tenant_id`,
`user_id`, `session_id`, `workflow_id` fields (not nested in `metadata`),
and `db.agent_logs.find({"tenant_id": "acme", "session_id": "s-1"})`
[`.explain()`](https://www.mongodb.com/docs/manual/reference/method/cursor.explain/)
reports an `IXSCAN` on the new compound index, not a `COLLSCAN`.

## Story 2 — LLM token & cost tracking

```python
huge_output = {"text": "x" * 100_000}  # forces existing truncation

nt.log_llm(
    model="gpt-5", provider="openai",
    prompt_tokens=300, completion_tokens=400, total_tokens=700,
    latency=812.3, cost={"input": 0.001, "output": 0.004},
    output=huge_output,
)
nt.flush()
```

**Expected outcome**: the stored document's `output` field is truncated
(`_truncated_value`) exactly as `log_event()` already truncates oversized
fields today, but `llm_usage.model`, `.provider`, `.prompt_tokens`,
`.completion_tokens`, `.total_tokens`, `.latency`, and `.cost` are all
present and complete.

## Story 3 — Health & dead-letter replay

```python
# Simulate a permanent delivery failure (e.g. point at an unreachable/invalid backend),
# then inspect and recover:
health = nt.trace_health()
assert health["dead_lettered"] >= 1

records = nt.export_dead_letters()
assert len(records) == health["dead_lettered"]

replayed = nt.replay()
assert replayed == len(records)
```

**Expected outcome**: `trace_health()` reflects the failure before
replay; after fixing the underlying delivery issue and calling `replay()`,
the events are redelivered and no longer appear in
`export_dead_letters()`.

## Story 4 — Zero-code-change SDK instrumentation

```bash
uv pip install -e ".[openai]"
```

```python
from nosql_trace.integrations.openai import trace_openai
from openai import OpenAI

client = trace_openai()(OpenAI())
client.chat.completions.create(model="gpt-5", messages=[{"role": "user", "content": "hi"}])
nt.flush()
```

**Expected outcome**: a trace event is recorded automatically with
`model`, `provider="openai"`, token usage, and `latency` populated — no
`log_event()`/`log_llm()` call appears in this snippet. Running
`python -c "import nosql_trace"` in a fresh virtualenv with **no** extras
installed still succeeds.

## Running the automated suite

```bash
uv run pytest tests/unit tests/integration tests/contract -k "identity or llm_usage or health or replay or integrations"
```
