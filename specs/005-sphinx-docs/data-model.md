# Data Model: Sphinx Documentation

No application data model changes — this feature is documentation
tooling/content only. "Entities" here are documentation artifacts.

## Sphinx project (`docs/`)

| File | Purpose |
|---|---|
| `docs/conf.py` | Theme (`sphinx_rtd_theme`), extensions (`autodoc`, `napoleon`, `viewcode`, `intersphinx`), `autodoc_mock_imports` for the seven optional SDK packages, project metadata (name/version pulled from `pyproject.toml` or hardcoded + kept in sync). |
| `docs/index.rst` | Root toctree: quickstart, choosing-a-backend, configuration, core-concepts, failure-modes, api-reference, contributing, performance. |
| `docs/quickstart.rst` | Install + first-trace example (README "Quickstart" content, ported). |
| `docs/configuration.rst` | Full `Config` field table (README "Configuration" content, ported). |
| `docs/core-concepts.rst` | Event/Trace/Span/Buffer/Sink/Flush-worker glossary (README "Core concepts" content, ported). |
| `docs/failure-modes.rst` | Failure-mode table (README "Failure modes & guarantees" content, ported). |
| `docs/api-reference.rst` | `automodule`/`autofunction`/`autoclass` directives for the public API surface (FR-003's function/class list). |
| `docs/contributing.rst` | Dev environment setup, test commands, benchmark commands, spec-kit `specs/NNN-feature/` workflow pointer (FR-005). |
| `docs/performance.rst` | Benchmark numbers + how to re-run them (README "Performance" content, ported). |

## `.readthedocs.yaml` (repo root)

RTD build config: `version`, `build.os`, `build.tools.python`,
`sphinx.configuration`, `python.install` (see research.md R5).

## `pyproject.toml` additions

- `[dependency-groups].docs`: `sphinx`, `sphinx_rtd_theme` — local
  contributor doc builds (`uv run --group docs sphinx-build ...`).
- `[project.optional-dependencies].docs`: same two packages — the
  pip-installable form RTD's build step uses (research.md R5).

## Docstrings added (code changes, not new entities)

`log_event()`, `span()`, `traced()`, `flush()` in `src/nosql_trace/api.py`
gain Google-style docstrings (params, returns, brief behavior note) so
`autodoc`+`napoleon` render complete reference entries — no signature or
behavior changes.
