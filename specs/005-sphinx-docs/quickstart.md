# Quickstart Validation: Sphinx Documentation

## Prerequisites

```bash
uv sync --group docs
```

## Build the docs

```bash
uv run sphinx-build -b html docs docs/_build/html
```

Expected: exit code 0, no errors. Open `docs/_build/html/index.html` and
confirm:

- The page renders with the Read the Docs theme (left sidebar nav, RTD
  color scheme).
- The toctree lists: Quickstart, Choosing a backend, Core concepts,
  Configuration, Failure modes & guarantees, API reference, Performance,
  Contributing.
- `api-reference.html` shows non-empty docstrings for `configure`, `trace`,
  `log_event`, `log_llm`, `span`, `traced`, `flush`, `trace_health`,
  `replay`, `replay_errors`, `export_dead_letters`, `get_trace`,
  `list_traces`, `EventKind`, `LogEvent`, `LLMUsage`.

## Build without SDK extras (mock-imports guard)

```bash
uv sync --group docs   # no [openai]/[anthropic]/etc extras installed
uv run sphinx-build -b html docs docs/_build/html -W
```

Expected: still exit code 0 with `-W` (warnings-as-errors) — proves
`autodoc_mock_imports` prevents the seven optional SDK integration modules
from breaking the build.

## Validate `.readthedocs.yaml`

```bash
python -c "import yaml; d = yaml.safe_load(open('.readthedocs.yaml')); \
  assert d['version'] == 2; \
  assert 'os' in d['build']; \
  assert 'python' in d['build']['tools']; \
  assert d['sphinx']['configuration'] == 'docs/conf.py'; \
  print('OK:', d)"
```

Expected: prints `OK: {...}` with no assertion error.

## Full local RTD-equivalent dry run

```bash
pip install -e ".[docs]"
sphinx-build -b html docs docs/_build/html
```

Expected: succeeds using only `pyproject.toml`-declared dependencies,
proving the `python.install` step in `.readthedocs.yaml` (pip + `.[docs]`)
is self-sufficient without `uv`.

Contract details: [contracts/docs-structure.md](./contracts/docs-structure.md).
Entities: [data-model.md](./data-model.md).

## Validation outcomes (2026-07-24)

- `uv run --group docs sphinx-build -b html docs docs/_build/html` — exit
  0, zero errors, zero warnings even with `-W` (warnings-as-errors).
- `docs/_build/html/index.html` confirmed referencing `sphinx_rtd_theme`
  assets (`_static/css/theme.css`, `_static/js/theme.js`).
- `docs/_build/html/api-reference.html` confirmed rendering non-empty
  docstrings for all 16 public names, including the four newly-added
  (`log_event`, `span`, `traced`, `flush`).
- No SDK extras installed in this environment at all — the `-W` build
  passing proves `autodoc_mock_imports` isn't even needed to avoid a
  failure in this repo's own dev env (extras genuinely aren't installed
  by default), and guards the case where a contributor *has* one installed
  locally but not all seven.
- `.readthedocs.yaml` passed the structural check (`version`, `build.os`,
  `build.tools.python`, `sphinx.configuration` all present).
- Full RTD-equivalent dry run: fresh venv, `pip install -e ".[docs]"`,
  then `python -m sphinx -b html docs docs/_build/html` (no `uv`
  involved) — exit 0, confirming the `python.install` step in
  `.readthedocs.yaml` is self-sufficient.
- Full pytest suite (`uv run pytest tests/`) re-run after the docstring
  additions: 117 passed, 3 skipped (unchanged from before this feature —
  proves the added docstrings are additive-only, no behavior change).
