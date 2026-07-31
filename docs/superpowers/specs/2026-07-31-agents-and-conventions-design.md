# Design: AGENTS.md and architecture conventions docs

## Goal

Establish durable, codebase-accurate guidance for AI agents and contributors:
a root `AGENTS.md` plus a per-domain documentation set under
`docs/architecture/`, in English, covering the full architecture.

## Decisions

- **Structure:** root `AGENTS.md` + per-domain files in `docs/architecture/`.
- **Scope:** full architecture (all layers + cross-cutting conventions), with
  the repository subsystem covered in depth as the project's core.
- **Language:** English (code identifiers and comments are already English).

## Deliverables

| File | Purpose |
|---|---|
| `AGENTS.md` | Entry point: summary, stack, commands, principles, working rules. |
| `docs/architecture/overview.md` | Layers, module map, dependency rules, data flow. |
| `docs/architecture/repositories.md` | Repository subsystem + the 4 governing principles + new-provider checklist. |
| `docs/architecture/templates.md` | `ProjectTemplate`, manifest loader, manifest DTO, exceptions. |
| `docs/architecture/cli.md` | Typer app, thin commands, generic `Prompt[T]`, registry/selector. |
| `docs/architecture/conventions.md` | Cross-cutting coding conventions. |

## Principles captured (repositories)

1. One template = one repository.
2. Repository is an abstraction; providers plug in via one contract.
3. Lifecycle: persist metadata -> cache -> refresh-on-use -> consume.
4. Registered via CLI; metadata stored in the platform data dir.

## Accuracy notes

- The git provider implementation (`repository/template/impl/git_.py`) is empty
  (WIP); documented as the intended contract and marked planned.
- `pyproject.toml` script entry `jforge = "jforge:main"` is inconsistent with
  the empty package `__init__.py`; documented as a known gap.
- The actual `CredentialKeyring` API (`store`/`retrieve`/`delete`/
  `has_credentials`, key `git:<url>`) supersedes the earlier auth design spec;
  documented as built.

## Out of scope

- Filling in the `GitTemplateRepository` implementation.
- Fixing the script entry-point inconsistency.
- Adding lint/typecheck tooling.
