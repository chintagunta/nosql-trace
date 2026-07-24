# Feature Specification: Sphinx Documentation (Users + Contributors)

**Feature Branch**: `005-sphinx-docs`

**Created**: 2026-07-24

**Status**: Draft

**Input**: User description: "Make sphinx documentation for users, and contributers in the dev
envionrment, and also make it ready to be published. And use theme sphinx_rtd_theme"

## User Scenarios & Testing *(mandatory)*

### User Story 1 - User-facing API/usage docs (Priority: P1)

A developer evaluating or integrating `nosql_trace` browses a documentation
site (not just the GitHub README) covering install, quickstart, backend
choice, configuration, and the full public API — organized as navigable
pages rather than one long README.

**Why this priority**: This is the primary reason to add Sphinx at all —
today's only docs are the README, which doesn't scale past one page and
isn't publishable to Read the Docs / a docs site.

**Independent Test**: Run `sphinx-build -b html docs docs/_build/html`
(or the Makefile target) with zero errors/warnings-as-errors, open
`docs/_build/html/index.html`, and navigate to install/quickstart/config/API
reference pages with content matching the current README's coverage.

**Acceptance Scenarios**:

1. **Given** a clean checkout with dev dependencies installed, **When** the
   docs are built, **Then** the build succeeds with no errors and produces
   an `index.html` plus at least: quickstart, configuration, API reference,
   and failure-modes pages.
2. **Given** the built site, **When** a page renders, **Then** it uses the
   `sphinx_rtd_theme` theme (verifiable via the generated HTML/CSS
   referencing the theme's assets).
3. **Given** the `nosql_trace` public API (docstrings on `configure()`,
   `log_event()`, `trace()`, etc.), **When** the API reference page is
   built, **Then** it is generated from those docstrings via
   `autodoc`/`napoleon` rather than hand-duplicated prose.

---

### User Story 2 - Contributor / dev-environment docs (Priority: P2)

A contributor setting up the project locally reads a "Development" section
covering `uv sync`, running tests (unit/integration/contract), running
benchmarks, and the branch/spec-kit workflow this repo already uses
(`specs/NNN-feature/`), so they don't have to reverse-engineer it from
`CLAUDE.md` and prior spec folders.

**Why this priority**: Lets new contributors ramp up from the docs site
instead of piecing together conventions from git history; secondary to
having the docs exist and build at all (US1).

**Independent Test**: A contributor page exists (`docs/contributing.rst`)
covering environment setup, test commands, and how a new `NNN-feature`
spec/plan/tasks cycle is added — verified by content review, not by having
a new contributor actually go through it.

**Acceptance Scenarios**:

1. **Given** the built docs site, **When** a contributor opens the
   "Contributing" page, **Then** they find `uv sync --dev`, the three test
   commands (unit/contract, integration, live-backend opt-in), and the
   benchmark commands already documented in the README's Development
   section.
2. **Given** the same page, **When** they look for "how do I start a new
   feature", **Then** it points at the existing `specs/NNN-feature-name/`
   convention and the constitution file, rather than duplicating spec-kit's
   own docs.

---

### User Story 3 - Publish-ready packaging (Priority: P1)

A maintainer wants to publish the docs to Read the Docs (or an equivalent
static host) with a single, standard config file, so a build succeeds
there without bespoke CI scripting.

**Why this priority**: "make it ready to be published" is explicit in the
request; without a working `.readthedocs.yaml` (or equivalent) the docs
exist locally but can't go live, which defeats the purpose alongside US1.

**Independent Test**: A `.readthedocs.yaml` at the repo root references
Python 3.12, installs the project via the existing `pyproject.toml`
dev/docs dependency group, and points at `docs/conf.py`; a local dry run
(`uv run sphinx-build -b html docs docs/_build/html`, the same command RTD
would invoke under the hood) succeeds with the same dependency set RTD
would install.

**Acceptance Scenarios**:

1. **Given** a fresh clone (no local dev artifacts), **When** dependencies
   are installed per `.readthedocs.yaml`'s config, **Then** the doc build
   succeeds using only `pyproject.toml`-declared dependencies (no
   undeclared implicit deps).
2. **Given** the `.readthedocs.yaml`, **When** it's validated against RTD's
   published schema/expectations (build.os, build.tools.python, sphinx
   config path), **Then** it has no missing required keys.

### Edge Cases

- What happens when a module fails to import during `autodoc` (e.g. an
  optional SDK integration module without its extra installed)? → Must not
  break the doc build; `autodoc_mock_imports` (or equivalent) covers the
  seven optional SDK integration modules under
  `nosql_trace.integrations.*` so the build succeeds without any extras
  installed.
- How does the doc build treat warnings? → `nitpicky`/`-W` (warnings as
  errors) is a maintainer choice recorded in research.md, not silently
  ignored either way.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The project MUST have a `docs/` Sphinx project (`conf.py`,
  `index.rst`, and content pages) buildable via
  `sphinx-build -b html docs docs/_build/html`.
- **FR-002**: The docs MUST use the `sphinx_rtd_theme` theme.
- **FR-003**: The docs MUST include a generated API reference for the
  public surface (`nosql_trace.configure`, `log_event`, `log_llm`, `span`,
  `traced`, `trace`, `flush`, `trace_health`, `replay`, `replay_errors`,
  `export_dead_letters`, `get_trace`, `list_traces`, `EventKind`,
  `LogEvent`, `LLMUsage`) via `sphinx.ext.autodoc` + `napoleon` (Google/
  NumPy-style docstring support), sourced from the existing code —
  docstrings MUST be added to the public API where currently absent, since
  the reference page is only as good as the docstrings driving it.
- **FR-004**: The docs MUST include user-facing pages equivalent in
  coverage to the current README sections: Why, Install, Quickstart,
  Choosing a backend, Core concepts, Configuration, Failure modes &
  guarantees, Performance.
- **FR-005**: The docs MUST include a Contributing/Development page
  covering environment setup (`uv sync --dev`), the three test-running
  modes already documented in the README, benchmarks, and a pointer to the
  spec-kit `specs/NNN-feature-name/` workflow used in this repo.
- **FR-006**: The repository MUST have a `.readthedocs.yaml` at its root
  configured for Python 3.12, installing project + doc dependencies via
  `pyproject.toml`, and building `docs/conf.py`.
- **FR-007**: Sphinx and its doc-build dependencies (`sphinx`,
  `sphinx_rtd_theme`) MUST be declared in `pyproject.toml` as a
  `dependency-groups` entry (e.g. `docs`) separate from the existing `dev`
  group, so `docs/`-only tooling isn't forced on every contributor running
  the test suite.
- **FR-008**: The doc build MUST succeed with zero Sphinx errors from a
  clean checkout using only declared dependencies (no manual/undeclared
  installs).
- **FR-009**: The doc build MUST NOT fail or warn-fatal due to the seven
  optional SDK integration modules (`nosql_trace.integrations.*`) being
  unimportable when their extras aren't installed.
- **FR-010**: The README MUST gain a short pointer to the published/buildable
  docs (badge or link) without duplicating content wholesale — the README
  remains the GitHub landing page; the Sphinx site is the fuller reference.

### Key Entities

- **Sphinx project (`docs/`)**: `conf.py` (theme, extensions, autodoc
  config, mock imports), `index.rst` (toctree), content pages
  (quickstart/configuration/api-reference/contributing/performance).
- **`.readthedocs.yaml`**: RTD build config — Python version, install step,
  Sphinx config path.
- **`docs` dependency group** (`pyproject.toml`): `sphinx`,
  `sphinx_rtd_theme`.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: `uv run --group docs sphinx-build -b html docs docs/_build/html`
  completes with exit code 0 and zero errors from a clean checkout.
- **SC-002**: The generated site's rendered pages reference
  `sphinx_rtd_theme`'s static assets (theme is actually applied, not just
  installed).
- **SC-003**: Every module-level public function/class listed in FR-003
  appears in the generated API reference HTML with its docstring rendered.
- **SC-004**: `.readthedocs.yaml` passes a local structural check against
  RTD's documented required keys (`version`, `build.os`,
  `build.tools.python`, `sphinx.configuration`).
- **SC-005**: A doc build run with none of the seven SDK extras installed
  still exits 0 (proves FR-009's mock-imports guard works).

## Assumptions

- Target publish host is Read the Docs (the user named `sphinx_rtd_theme`,
  the de facto RTD-ecosystem theme); `.readthedocs.yaml` is the concrete
  "ready to be published" artifact rather than a generic static-hosting
  config. If the user actually intends a different host later, the same
  `docs/` Sphinx project still applies — only the hosting config would
  change.
- No versioned-docs (multiple released versions side-by-side) requirement
  in scope; single current-`main` doc build only.
- No requirement to auto-publish on every push (e.g. GitHub Actions doc
  deploy) — RTD's own webhook-based build-on-push, once the repo is
  imported there, covers "ready to be published"; CI automation beyond
  `.readthedocs.yaml` is out of scope unless requested.
- Docstrings will be added/extended on public API functions that currently
  lack them (per FR-003) as part of this feature, since that's required for
  a non-empty autodoc reference — this is additive documentation only, no
  behavior change.
