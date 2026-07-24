# Implementation Plan: Sphinx Documentation (Users + Contributors)

**Branch**: `005-sphinx-docs` | **Date**: 2026-07-24 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/005-sphinx-docs/spec.md`

## Summary

Add a Sphinx documentation project (`docs/`) using `sphinx_rtd_theme`,
covering both user-facing usage docs (ported/expanded from the README) and
a contributor/dev-environment page, with an autodoc-generated API
reference. Make it publish-ready via a root `.readthedocs.yaml` and a new
`docs` dependency group. Add the four missing public-API docstrings
(`log_event`, `span`, `traced`, `flush`) so the API reference isn't
visibly incomplete.

## Technical Context

**Language/Version**: Python 3.12 (unchanged).

**Primary Dependencies**: `sphinx>=7.2`, `sphinx_rtd_theme>=2.0` — new,
isolated to a `docs` dependency group / `docs` optional-dependency group
(not the base install, not the `dev` test group).

**Storage**: N/A.

**Testing**: No pytest changes. Verification is a reproducible Sphinx
build command (`sphinx-build -b html docs docs/_build/html`, with and
without `-W`, with and without SDK extras) — see research.md R6.

**Target Platform**: Static HTML site, buildable locally and on Read the
Docs (`ubuntu-24.04` RTD build image).

**Project Type**: library (unchanged) + new `docs/` documentation project
alongside it.

**Performance Goals**: N/A (docs build, not a runtime path).

**Constraints**: Doc build must succeed with zero SDK extras installed
(`autodoc_mock_imports`); must not add any dependency to the base
`dependencies` list in `pyproject.toml`.

**Scale/Scope**: ~9 new `docs/*.rst` files + `docs/conf.py`, one root
`.readthedocs.yaml`, `pyproject.toml` additions (`docs` dependency group +
optional-dependency group), 4 new docstrings in `src/nosql_trace/api.py`,
a short README pointer. No changes to `src/nosql_trace/` behavior.

## Constitution Check

- **I. Library-First**: PASS — no change to module structure; docs
  describe the existing self-contained library.
- **II. CLI Interface**: N/A — same justification as features 001-004:
  embedded library, no CLI surface; this feature adds no new I/O boundary
  (research.md R7).
- **III. Test-First (NON-NEGOTIABLE)**: Adapted, not violated — there is no
  application behavior to Red-Green-Refactor against. The build-succeeds/
  build-fails Sphinx invocation is this feature's correctness oracle
  (research.md R6), verified before marking the feature done, the same way
  `quickstart.md` manual validation already serves as the acceptance gate
  for non-behavioral polish tasks in 003/004.
- **IV. Integration Testing**: N/A — no Mongo/Dynamo connection or
  tracing/instrumentation code is touched.
- **V. Simplicity & Observability**: PASS — two new dependencies
  (`sphinx`, `sphinx_rtd_theme`), both isolated to an opt-in group, exactly
  matching what the user asked for; no docs-generation abstraction beyond
  Sphinx's own `autodoc`/`napoleon` (no custom doc-generation scripts).

No violations; Complexity Tracking not needed.

## Project Structure

### Documentation (this feature)

```text
specs/005-sphinx-docs/
├── plan.md                    # This file
├── spec.md                    # Feature spec
├── research.md                # Phase 0 — 7 resolved decisions
├── data-model.md               # Phase 1 — doc artifacts + pyproject additions
├── contracts/docs-structure.md # Phase 1 — toctree/API-reference/build contracts
└── quickstart.md               # Phase 1 — validation guide
```

### Source Code (repository root)

```text
docs/
├── conf.py                # theme, extensions, autodoc_mock_imports, project metadata
├── index.rst              # root toctree
├── quickstart.rst         # README "Why/Install/Quickstart/..." content, ported
├── choosing-a-backend.rst # README "Choosing a backend" content, ported
├── core-concepts.rst      # README "Core concepts" content, ported
├── configuration.rst      # README "Configuration" content, ported
├── failure-modes.rst      # README "Failure modes & guarantees" content, ported
├── api-reference.rst      # autodoc directives for the public API
├── performance.rst        # README "Performance" content, ported
└── contributing.rst       # dev env setup, test commands, spec-kit workflow

.readthedocs.yaml          # NEW — RTD build config (research.md R5)

pyproject.toml             # MODIFIED — [dependency-groups].docs +
                            #   [project.optional-dependencies].docs

src/nosql_trace/api.py     # MODIFIED — docstrings added to log_event(),
                            #   span(), traced(), flush()

README.md                  # MODIFIED — short pointer to the docs site (FR-010)
```

**Structure Decision**: New top-level `docs/` Sphinx project sitting
alongside the existing `src/`/`tests/`/`benchmarks/` layout; no changes to
the library's own package structure. This is purely additive tooling.

## Implementation Order (informs /speckit-tasks)

1. `pyproject.toml` dependency groups (`docs` in both
   `[dependency-groups]` and `[project.optional-dependencies]`).
2. Docstrings for `log_event()`, `span()`, `traced()`, `flush()`.
3. `docs/conf.py` (theme + extensions + mock imports).
4. Content pages ported from README (quickstart, choosing-a-backend,
   core-concepts, configuration, failure-modes, performance) — independent
   of each other, can proceed in any order.
5. `docs/api-reference.rst` (depends on step 2's docstrings existing).
6. `docs/contributing.rst`.
7. `docs/index.rst` toctree wiring all pages together.
8. `.readthedocs.yaml`.
9. README pointer + full build verification (with/without `-W`, with/
   without SDK extras) per quickstart.md.

## Complexity Tracking

*No constitution violations — table not needed.*
