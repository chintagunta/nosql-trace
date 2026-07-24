# Research: Sphinx Documentation

## R1. Sphinx version & extension set

- **Decision**: `sphinx>=7.2` (last major line supporting Python 3.12 cleanly
  and current `sphinx_rtd_theme` releases), extensions:
  `sphinx.ext.autodoc`, `sphinx.ext.napoleon` (Google/NumPy docstrings),
  `sphinx.ext.viewcode` (linked source), `sphinx.ext.intersphinx` (stdlib
  cross-refs), `sphinx_rtd_theme` as `html_theme`.
- **Rationale**: This is the standard, minimal extension set for an
  autodoc-driven API reference; no MyST/Markdown parser needed since content
  pages are authored in reStructuredText (`.rst`) — consistent with Sphinx's
  native format and avoids adding `myst-parser` as a dependency for no
  functional gain (constitution Principle V: minimal deps).
- **Alternatives considered**: `furo` theme — rejected, user explicitly
  named `sphinx_rtd_theme`. MyST/Markdown — rejected, adds a dependency
  with no requirement driving it.

## R2. Dependency placement

- **Decision**: New `[dependency-groups] docs = ["sphinx>=7.2",
  "sphinx_rtd_theme>=2.0"]` in `pyproject.toml`, separate from `dev`.
- **Rationale**: FR-007 — doc tooling shouldn't be forced on every
  contributor running `uv run pytest`; `uv run --group docs sphinx-build...`
  installs only when building docs. Mirrors the existing `dev` group
  pattern already used for `pytest`/`mongomock`/`moto`.
- **Alternatives considered**: Adding to `dev` group directly — rejected,
  conflates test deps with doc-build deps for no benefit.

## R3. autodoc + optional SDK integrations

- **Decision**: `autodoc_mock_imports = ["openai", "anthropic",
  "langchain_core", "crewai", "agno", "llama_index", "pydantic_ai"]` in
  `conf.py`, plus excluding `nosql_trace.integrations.*` from the toctree's
  autodoc directives (documented narratively in the SDK-integrations README
  section instead of per-module autodoc, since their public surface is a
  single decorator function each, already covered in the Quickstart's
  "SDK auto-instrumentation" prose).
- **Rationale**: FR-009 / Edge Case — a clean checkout with the `docs` group
  only (no SDK extras) must not fail `autodoc` trying to import e.g.
  `nosql_trace.integrations.openai`, which imports `openai` at call time via
  `require_extra()`. Mocking the seven SDK packages lets autodoc still
  import the integration modules if referenced, without requiring the
  extras.
- **Alternatives considered**: Installing all seven SDK extras in the RTD
  build — rejected, bloats the publish environment and contradicts "opt-in
  extras, zero impact on base install" from the SDK feature's own design.

## R4. Docstring coverage gap

- **Decision**: Add Google-style docstrings to the four public API
  functions currently undocumented — `log_event()`, `span()`, `traced()`,
  `flush()` — as part of this feature's implementation (not a separate
  follow-up), since FR-003's autodoc reference is only as complete as the
  docstrings backing it. `_build_and_push_event` stays undocumented
  (private, leading underscore, excluded from autodoc via `:members:`
  defaults).
- **Rationale**: `trace()`, `log_llm()`, `trace_health()`, `replay()`,
  `replay_errors()`, `export_dead_letters()`, `get_trace()`,
  `list_traces()` already have docstrings from prior features (003/004);
  the four gaps are the oldest, pre-existing public functions from feature
  001 that predate the project's own docstring convention.
- **Alternatives considered**: Leaving the gaps and letting autodoc render
  bare signatures — rejected, produces a visibly incomplete-looking
  reference page for exactly the four most commonly used functions
  (`log_event`, `span`, `traced`, `flush`).

## R5. Read the Docs config shape

- **Decision**: `.readthedocs.yaml` at repo root:
  ```yaml
  version: 2
  build:
    os: ubuntu-24.04
    tools:
      python: "3.12"
  sphinx:
    configuration: docs/conf.py
  python:
    install:
      - method: pip
        path: .
        extra_requirements:
          - docs
  ```
- **Rationale**: RTD's documented schema requires `version`, `build.os`,
  `build.tools.python`, and either `sphinx.configuration` or `mkdocs.
  configuration`. Installing via `pip install .[docs]` (PEP 621 optional
  dependency group syntax) is what RTD's pip-based installer supports;
  `uv`-native builds aren't yet a first-class RTD build backend, so the
  `docs` **PEP 621 optional-dependency group** (`[project.optional-
  dependencies]`) is used for the RTD-visible install path specifically —
  separate from the `uv`-native `[dependency-groups]` entry used for local
  contributor builds. Both point at the same two packages; kept in sync as
  a documented pair in `pyproject.toml` comments (research trade-off, not a
  bug) since `[dependency-groups]` (PEP 735) isn't installable by `pip
  install .[group]` syntax the way `[project.optional-dependencies]` is.
- **Alternatives considered**: `sphinx.fail_on_warning: true` — left off by
  default (maintainer choice per spec Edge Cases) since Google-style
  napoleon docstrings can trip minor cross-reference warnings on first
  pass; can be flipped on later once the reference stabilizes.

## R6. Test-First principle applied to a docs feature

- **Decision**: "Test" for this feature = a reproducible build-verification
  command (`uv run --group docs sphinx-build -b html docs docs/_build/html
  -W` for the SC-001/SC-005 scenarios, run once without SDK extras and once
  with `-W` to catch autodoc import failures), not a pytest suite — no
  application behavior changes, so there's nothing for `pytest` to assert
  against. This mirrors how `quickstart.md`-style manual validation was
  already accepted for non-code-behavior polish tasks in 003/004
  (`quickstart.md` manual validation, not a pytest file).
- **Rationale**: Constitution Principle III targets application behavior;
  a Sphinx build is itself the correctness oracle for a docs feature (it
  either builds clean or it doesn't).

## R7. CLI Interface principle (Principle II) applicability

- **Decision**: N/A, same justification as every prior feature (001-004)
  — `nosql_trace` is an embedded library with no CLI surface; this feature
  adds documentation, not a new I/O boundary.
