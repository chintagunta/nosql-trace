---

description: "Task list for Sphinx Documentation (Users + Contributors, publish-ready)"
---

# Tasks: Sphinx Documentation

**Input**: Design documents from `/specs/005-sphinx-docs/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/docs-structure.md, quickstart.md

**Tests**: Not applicable as pytest — this is a docs-tooling feature with no
application behavior change. Per research.md R6, the correctness oracle is
a reproducible `sphinx-build` invocation; build-verification tasks are
embedded in each story's own phase instead of a separate test phase.

**Organization**: Tasks grouped by user story (spec.md priorities: US1=P1,
US2=P2, US3=P1).

## Format: `[ID] [P?] [Story] Description`

## Path Conventions

New top-level `docs/` Sphinx project; `pyproject.toml` and
`src/nosql_trace/api.py` get additive changes only (no behavior change to
the latter — docstrings only).

---

## Phase 1: Setup

- [X] T001 Add `[dependency-groups].docs = ["sphinx>=7.2", "sphinx_rtd_theme>=2.0"]` to `pyproject.toml`
- [X] T002 Add `[project.optional-dependencies].docs = ["sphinx>=7.2", "sphinx_rtd_theme>=2.0"]` to `pyproject.toml` (RTD's pip-based installer target; kept identical to T001's pair per research.md R5)
- [X] T003 Run `uv sync --group docs` to confirm the new group resolves and installs cleanly

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: The four missing docstrings and `docs/conf.py` are consumed by every content page and the API reference — must exist before any story's pages can be authored/verified.

- [X] T004 [P] Add a Google-style docstring to `log_event()` in `src/nosql_trace/api.py` (params, return value, one-line behavior note — no signature/behavior change)
- [X] T005 [P] Add a Google-style docstring to `span()` in `src/nosql_trace/api.py`
- [X] T006 [P] Add a Google-style docstring to `traced()` in `src/nosql_trace/api.py`
- [X] T007 [P] Add a Google-style docstring to `flush()` in `src/nosql_trace/api.py`
- [X] T008 Create `docs/conf.py`: `html_theme = "sphinx_rtd_theme"`; extensions `sphinx.ext.autodoc`, `sphinx.ext.napoleon`, `sphinx.ext.viewcode`, `sphinx.ext.intersphinx`; `autodoc_mock_imports = ["openai", "anthropic", "langchain_core", "crewai", "agno", "llama_index", "pydantic_ai"]` (research.md R1/R3); project metadata (name/author/version) sourced from `pyproject.toml`'s `version = "0.2.0"` (depends on T004-T007 existing so autodoc has content to render, though conf.py itself has no code dependency)

**Checkpoint**: Foundation ready — docstrings exist, `conf.py` configured; content-page authoring can begin

---

## Phase 3: User Story 1 - User-facing API/usage docs (Priority: P1) 🎯 MVP

**Goal**: A buildable Sphinx site with quickstart/config/API-reference/failure-modes pages using `sphinx_rtd_theme`, matching the README's user-facing coverage.

**Independent Test**: `uv run sphinx-build -b html docs docs/_build/html` exits 0; `docs/_build/html/index.html` renders with the RTD theme and links to quickstart/configuration/api-reference/failure-modes pages with content matching the README.

### Implementation for User Story 1

- [X] T009 [P] [US1] Create `docs/quickstart.rst`: port README's "Why", "Install", "Quickstart", "Wrapping existing functions", "Recording an event without a span", "Identity-scoped tracing", "LLM token & cost tracking", "Operational health & dead-letter replay", "Sampling, redaction, and reading traces back", "SDK auto-instrumentation" sections
- [X] T010 [P] [US1] Create `docs/choosing-a-backend.rst`: port README's "Choosing a backend" section (including "MongoDB-API-compatible flavors" subsection)
- [X] T011 [P] [US1] Create `docs/core-concepts.rst`: port README's "Core concepts" table
- [X] T012 [P] [US1] Create `docs/configuration.rst`: port README's "Configuration" code block + release note about `durable_push`
- [X] T013 [P] [US1] Create `docs/failure-modes.rst`: port README's "Failure modes & guarantees" table
- [X] T014 [US1] Create `docs/api-reference.rst`: `automodule`/`autofunction`/`autoclass` directives for `configure`, `trace`, `log_event`, `log_llm`, `span`, `traced`, `flush`, `trace_health`, `replay`, `replay_errors`, `export_dead_letters`, `get_trace`, `list_traces`, `EventKind`, `LogEvent`, `LLMUsage` (depends on T004-T008)
- [X] T015 [US1] Create `docs/performance.rst`: port README's "Performance" table + benchmark run commands
- [X] T016 [US1] Create `docs/index.rst` with toctree ordering: quickstart, choosing-a-backend, core-concepts, configuration, failure-modes, api-reference, performance, contributing (contributing added in US2; wire a placeholder entry now, filled by T018) (depends on T009-T015)
- [X] T017 [US1] Run `uv run --group docs sphinx-build -b html docs docs/_build/html` and fix any errors/broken references until it exits 0; verify `_static` assets reference `sphinx_rtd_theme` (SC-001, SC-002, SC-003)

**Checkpoint**: User Story 1 fully functional and independently testable/deliverable as MVP for this feature

---

## Phase 4: User Story 3 - Publish-ready packaging (Priority: P1)

**Goal**: A root `.readthedocs.yaml` that builds this docs project on Read the Docs using only `pyproject.toml`-declared dependencies.

**Independent Test**: `python -c "import yaml; ..."` structural check (quickstart.md) passes; `pip install -e ".[docs]" && sphinx-build -b html docs docs/_build/html` succeeds from a clean checkout.

**Note**: Independent of User Story 2 (contributing page); depends on User Story 1's `docs/` project existing to have something to build.

### Implementation for User Story 3

- [X] T018 [US3] Create `.readthedocs.yaml` at repo root per research.md R5 (`version: 2`, `build.os: ubuntu-24.04`, `build.tools.python: "3.12"`, `sphinx.configuration: docs/conf.py`, `python.install` via `pip install .[docs]`)
- [X] T019 [US3] Run quickstart.md's `.readthedocs.yaml` structural validation (`yaml.safe_load` + required-key assertions) and fix any missing keys
- [X] T020 [US3] Run quickstart.md's "Full local RTD-equivalent dry run" (`pip install -e ".[docs]"` then `sphinx-build`) in a scratch venv and confirm it succeeds without `uv` (SC-004)
- [X] T021 [US3] Run the "Build without SDK extras" scenario from quickstart.md (`sphinx-build ... -W` with no SDK extras installed) and confirm exit 0 (SC-005, validates T008's mock imports)

**Checkpoint**: User Stories 1 and 3 both work independently — docs build locally and are publish-ready

---

## Phase 5: User Story 2 - Contributor / dev-environment docs (Priority: P2)

**Goal**: A Contributing page covering environment setup, test commands, benchmarks, and the spec-kit `specs/NNN-feature-name/` workflow.

**Independent Test**: `docs/contributing.rst` exists and is reachable from the built site's toctree; content review confirms `uv sync --dev`, the three test-running commands, benchmark commands, and the spec-kit workflow pointer are present.

### Implementation for User Story 2

- [X] T022 [US2] Create `docs/contributing.rst`: port README's "Development" section (`uv sync --dev`, unit/contract tests, integration tests, live-backend opt-in tests, benchmark commands) plus a new subsection pointing at the `specs/NNN-feature-name/` convention and `.specify/memory/constitution.md` for how a new feature cycle is started
- [X] T023 [US2] Update `docs/index.rst`'s toctree to include `contributing` (replaces T016's placeholder)
- [X] T024 [US2] Rebuild (`sphinx-build -b html docs docs/_build/html`) and confirm the Contributing page renders and is linked from the nav sidebar

**Checkpoint**: All three user stories independently functional

---

## Phase 6: Polish & Cross-Cutting Concerns

- [X] T025 [P] Add a short docs-site pointer (badge or link) to `README.md`'s header per FR-010, without duplicating ported content
- [X] T026 [P] Add `docs/_build/` to `.gitignore` (build output must not be committed)
- [X] T027 Full validation pass: re-run every command in `quickstart.md` end-to-end (build, no-SDK-extras build with `-W`, `.readthedocs.yaml` structural check, RTD-equivalent pip dry run) and record outcomes in `quickstart.md`
- [X] T028 Mark all tasks in this file `[X]`

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies
- **Foundational (Phase 2)**: Depends on Setup only — docstrings (T004-T007) and `conf.py` (T008) block every content-authoring task that follows
- **User Story 1 (Phase 3)**: Depends on Foundational — this feature's MVP
- **User Story 3 (Phase 4)**: Depends on User Story 1 (needs `docs/` to exist to point RTD at) — independent of User Story 2
- **User Story 2 (Phase 5)**: Depends on User Story 1's `docs/index.rst` existing (T016) — independent of User Story 3
- **Polish (Phase 6)**: Depends on all three user stories being complete

### Parallel Opportunities

- T001-T002 in parallel (different sections of the same file, but non-overlapping — coordinate if touching the same lines).
- T004-T007 (four docstrings, same file `api.py`, different functions) in parallel.
- Within US1: T009-T013 (five independent `.rst` content pages) fully parallel; T014 depends on T004-T008; T015 independent; T016 depends on T009-T015.
- US2 and US3 can proceed in parallel once US1's Phase 3 checkpoint is reached.
- T025-T026 in Polish in parallel.

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1: Setup
2. Phase 2: Foundational (docstrings + conf.py)
3. Phase 3: User Story 1 (full user-facing site)
4. **STOP and VALIDATE**: `sphinx-build -b html docs docs/_build/html` exits 0, RTD theme renders, API reference is populated
5. This is the MVP: a browsable, themed docs site covering all user-facing README content

### Incremental Delivery

1. Setup + Foundational → ready
2. US1 (user docs) → validate independently → MVP for this feature
3. US3 (RTD publish-readiness) → validate independently → can ship alongside or right after US1
4. US2 (contributor docs) → validate independently → can proceed in parallel with US3
5. Polish (README pointer, gitignore, full quickstart re-validation)

## Notes

- No changes to `nosql_trace`'s public API signatures or runtime behavior —
  this feature is additive documentation + build tooling only.
- Coordinate on `pyproject.toml` across T001/T002 — same file, different
  sections (`[dependency-groups]` vs `[project.optional-dependencies]`).
- Coordinate on `docs/index.rst` across T016 (US1, initial toctree) and
  T023 (US2, adds `contributing` entry) — same file, sequential.
- Build-verification tasks (T017, T019-T021, T024, T027) are this
  feature's substitute for pytest per research.md R6 — run them, don't
  skip them, before marking a phase's checkpoint reached.
