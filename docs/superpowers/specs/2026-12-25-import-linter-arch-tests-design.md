# Import-linter architecture contracts — design (small change)

Date: 2026-12-25
Status: approved in conversation

## Intent

Encode the layered-architecture rules of `docs/architecture/overview.md` as
executable checks so layer violations fail the normal test run, not just code
review.

## Goals

- One declarative import-linter `layers` contract in `pyproject.toml`, matching
  the actual dependency graph (verified by scanning all `jforge.*` imports).
- Arch checks run as part of `uv run pytest` - no new command, no runner script.
- `uv run lint-imports` still works standalone off the same config.

## Non-goals

- No pytest-archon: its rules would duplicate the contract in a second DSL.
- No runner script (`tests.py` / console-script / poe): a pytest test calling
  import-linter's API makes them redundant.
- No runtime dependency: `import-linter` lives in the `dev` group only.

## Approaches considered

1. **import-linter contract + pytest test calling `use_cases.lint_imports()`**
   (chosen) - declarative config, single source of truth, falls in the normal
   pytest run. `use_cases.lint_imports` is semi-public (the documented Python
   API covers only `read_configuration`; the lint function is the CLI's core,
   stable in practice). Fallback if it ever breaks: a subprocess call of
   `lint-imports` inside the same test.
2. pytest-archon only - rules as code, weaker rule set, slow-moving project.
3. Both tools - same rules encoded twice in two DSLs; drift risk.
4. `uv run tests` runner (tests.py / `[project.scripts]` / poe) - superseded
   by 1; a `tests` console script would ship a dev command in the published
   package.

## The contract

Derived from the verified import graph; current code has zero violations
(TYPE_CHECKING-only cross imports are `cli -> git`, downward):

```toml
[tool.importlinter]
root_packages = ["jforge"]

[[tool.importlinter.contracts]]
name = "Layered architecture per docs/architecture/overview.md"
type = "layers"
layers = [
    "jforge.main",
    "jforge.cli",
    "jforge.service",
    "jforge.plugins",
    "jforge.repository",
    "jforge.template",
    "jforge.config | jforge.git",
    "jforge.dto",
    "jforge.enums | jforge.exceptions | jforge.logger",
]
```

Deliberately stricter than the overview diagram: plugins and repository import
template, so template sits one row below them; a strict layers contract
forbids same-row imports. `jforge/__init__` and root-level modules are
unchecked (non-exhaustive contract). TYPE_CHECKING imports stay checked
(default) - they are conceptual coupling too.

## Left to the builder

- Test shape: `tests/test_architecture/test_import_contracts.py` calls
  `lint_imports(cache_dir=None)` (caching off for determinism); standalone
  `lint-imports` caching writes `.import_linter_cache/`, gitignored.
- Docs sync: AGENTS.md common commands, README dev block, overview.md note.
