# Contract: Documentation Site Structure

## Toctree (`docs/index.rst`)

Fixed page set and order (FR-004/FR-005):

1. `quickstart` — Why + Install + Quickstart + wrapping-functions +
   recording-without-a-span + identity-scoped tracing + LLM cost tracking +
   health/replay + sampling/redaction/read-API + SDK auto-instrumentation
2. `choosing-a-backend` — backend selection, Mongo-API-compatible flavors
3. `core-concepts` — Event/Trace/Span/Buffer/Sink/Flush-worker glossary
4. `configuration` — full `Config` field reference table
5. `failure-modes` — failure-mode/behavior table
6. `api-reference` — autodoc-generated public API
7. `performance` — benchmark numbers + how to re-run
8. `contributing` — dev environment, tests, benchmarks, spec-kit workflow

## API reference contract (`docs/api-reference.rst`)

Must render, via `autodoc`, one entry per public name currently exported
from `nosql_trace/__init__.py`:

```
configure, trace, log_event, log_llm, span, traced, flush, trace_health,
replay, replay_errors, export_dead_letters, get_trace, list_traces,
EventKind, LogEvent, LLMUsage
```

Each entry's docstring must be non-empty in the rendered HTML (verifies
research.md R4's docstring-gap fix landed).

## Build contract

- Command: `uv run --group docs sphinx-build -b html docs docs/_build/html`
- Exit code: `0`
- No SDK extras installed in the build environment (verifies R3's mock-
  imports guard).
- Rendered `docs/_build/html/index.html` references `sphinx_rtd_theme`
  static assets (`_static/css/theme.css` or equivalent RTD-theme path).

## `.readthedocs.yaml` contract

Required top-level keys present: `version`, `build.os`,
`build.tools.python`, `sphinx.configuration`. `python.install` resolves the
`docs` optional-dependency group from `pyproject.toml`.
