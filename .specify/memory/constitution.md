<!--
Sync Impact Report
Version change: none → 1.0.0 (initial ratification)
Modified principles: n/a (first fill of template)
Added sections: Core Principles (5), Additional Constraints, Development Workflow, Governance
Removed sections: none
Templates requiring updates:
  - .specify/templates/plan-template.md: ✅ generic, no changes needed
  - .specify/templates/spec-template.md: ✅ generic, no changes needed
  - .specify/templates/tasks-template.md: ✅ generic, no changes needed
  - .claude/skills/speckit-*: ✅ no agent-specific references found
Follow-up TODOs: none
-->

# mongo-trace Constitution

## Core Principles

### I. Library-First
Every feature starts as a standalone, importable Python module; no logic lives only in
a script or notebook. Modules must be self-contained, independently testable, and have
a clear single purpose — no dumping-ground "utils" modules for unrelated code.

### II. CLI Interface
Every module exposes its core functionality via a CLI entry point (args in, stdout for
results, stderr for errors/logs). Support both human-readable and JSON output where the
data is structured, so the tool is scriptable and pipeable.

### III. Test-First (NON-NEGOTIABLE)
TDD is mandatory: write a failing test, confirm it fails, then implement until it
passes (Red-Green-Refactor). No implementation code is merged without a preceding test
that exercised the intended behavior.

### IV. Integration Testing
Any code that talks to MongoDB (connections, queries, tracing/instrumentation hooks)
requires an integration test against a real or containerized Mongo instance — mocks
alone are not sufficient proof the tracing behavior is correct.

### V. Simplicity & Observability
Start with the simplest design that solves the stated problem (YAGNI); add abstraction
only when a second real use case demands it. Since this project traces/instruments
Mongo activity, structured logging and clear text I/O are required throughout so
behavior is debuggable from logs alone.

## Additional Constraints

- Python >= 3.12, managed with `uv` (per `pyproject.toml`).
- Keep `dependencies` in `pyproject.toml` minimal; justify any new dependency against
  the Simplicity principle before adding it.

## Development Workflow

- Changes land via small, reviewable commits with a passing test suite.
- Any change touching Mongo query/tracing behavior must include or update an
  integration test per Principle IV before merge.

## Governance

This constitution supersedes ad-hoc practice for this repository. Amendments require:
updating this file, recording the change in the Sync Impact Report header, and a
version bump per semantic versioning (MAJOR: incompatible principle removal/redefinition;
MINOR: new principle or materially expanded guidance; PATCH: wording/clarification only).
All feature plans and PRs must verify compliance with these principles; unjustified
complexity must be called out and resolved before merge.

**Version**: 1.0.0 | **Ratified**: 2026-07-08 | **Last Amended**: 2026-07-08
