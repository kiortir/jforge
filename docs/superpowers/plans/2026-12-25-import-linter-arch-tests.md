# Import-linter Architecture Contracts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Enforce the layered architecture of `docs/architecture/overview.md` via an import-linter contract that fails the normal `uv run pytest` run.

**Architecture:** One declarative `layers` contract in `pyproject.toml` (`[tool.importlinter]`), checked by a single pytest test that calls `importlinter.application.use_cases.lint_imports()` - the same core the `lint-imports` CLI wraps. `uv run lint-imports` remains usable standalone off the same config.

**Tech Stack:** import-linter >= 2.18 (dev group, grimp-based static import graph), pytest, uv.

**Spec:** `docs/superpowers/specs/2026-12-25-import-linter-arch-tests-design.md`

## Global Constraints

- Python 3.14, uv packaging (`uv_build`); `import-linter` goes to `[dependency-groups] dev`, never `[project.dependencies]` or `[project.optional-dependencies]`.
- The published package gains no new console scripts and no new runtime deps.
- Commits follow Conventional Commits (`chore:`, `test:`, `docs:`).
- No work is done without `uv run pytest` green at the end of each task.
- Contract layers list must stay byte-identical to the spec's TOML block.
- All repo docs (AGENTS.md, README, overview.md) are English.

## Review Focus

- Contract silently green because a violating import sits in a module outside the layers (e.g. `jforge/__init__.py`, root `main.py`) - pinned by the negative check in Task 1 (violation inside a listed container must fail).
- Same-layer sibling import (e.g. `git -> config`) sneaking in as "not upward" - pinned by Task 1's negative check, which breaks the contract on exactly such a sibling import.
- Stale `.import_linter_cache` masking a real violation in the pytest run - pinned by Task 2's test calling `lint_imports(cache_dir=None)` (caching disabled in tests; only standalone `lint-imports` caches).
- TYPE_CHECKING-only cross-layer imports - currently all `cli -> git` (downward, legal); the contract keeps them checked by default, Task 1's first run verifies green.

---

### Task 1: import-linter dependency, contract config, standalone check

**Files:**
- Modify: `pyproject.toml` (`[dependency-groups].dev` and new `[tool.importlinter]` section)
- Modify: `.gitignore` (append cache entry)

**Interfaces:**
- Consumes: nothing.
- Produces: `[tool.importlinter]` config read by `uv run lint-imports` and by Task 2's `lint_imports(cache_dir=None)`; `importlinter` importable in the dev environment.

- [ ] **Step 1: Add the dev dependency**

Run: `uv add --dev "import-linter>=2.18"`
Expected: `pyproject.toml` dev group gains `"import-linter>=2.18"`, `uv.lock` updated, sync succeeds.

- [ ] **Step 2: Add the contract to `pyproject.toml`**

Append at the end of the file, byte-identical to the spec:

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

- [ ] **Step 3: Append to `.gitignore`**

Add a new section at the end of the file:

```
# Import Linter graph cache (created by standalone lint-imports)
.import_linter_cache/
```

- [ ] **Step 4: Run the contract standalone**

Run: `uv run lint-imports`
Expected: exit code 0, output reports the contract "Layered architecture per docs/architecture/overview.md" as KEPT, `Broken contracts: 0`.

- [ ] **Step 5: Negative check - contract must bite**

Append the line `import jforge.config` at the end of `src/jforge/git/keyring.py`, then run `uv run lint-imports`.
Expected: non-zero exit, output reports the contract as BROKEN with a violation for `jforge.git` importing `jforge.config` (same-layer siblings are forbidden by the layers contract).
Then revert the line exactly (`git checkout -- src/jforge/git/keyring.py`) and re-run `uv run lint-imports` to confirm green.

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml uv.lock .gitignore
git commit -m "chore: enforce layering with import-linter contract"
```

### Task 2: pytest architecture test

**Files:**
- Create: `tests/test_architecture/__init__.py` (empty, matches existing convention)
- Create: `tests/test_architecture/test_import_contracts.py`

**Interfaces:**
- Consumes: Task 1's `[tool.importlinter]` config and the `importlinter` package from the dev group.
- Produces: test `tests/test_architecture/test_import_contracts.py::test_import_contracts_kept`, part of every `uv run pytest` run.

- [ ] **Step 1: Write the test**

```python
"""Architecture contract checks via import-linter.

Runs the same contract core as the ``lint-imports`` CLI inside the normal
pytest run. Caching is disabled for determinism: a fresh import graph is
built every run.
"""

from importlinter.application.use_cases import lint_imports


def test_import_contracts_kept():
    assert lint_imports(cache_dir=None) is True
```

- [ ] **Step 2: Run the test to verify it passes**

Run: `uv run pytest tests/test_architecture -v`
Expected: PASS (the contract is green per Task 1).

- [ ] **Step 3: Negative check - the test must fail on a violation**

Append `import jforge.cli` to `src/jforge/enums/repository/repository_type.py`, run `uv run pytest tests/test_architecture -v`.
Expected: FAIL on the assertion; captured output shows the BROKEN contract report.
Then revert (`git checkout -- src/jforge/enums/repository/repository_type.py`) and re-run to confirm PASS.

- [ ] **Step 4: Run the full suite**

Run: `uv run pytest`
Expected: all tests pass (previously 355 passed + the new one = 356, 1 skipped).

- [ ] **Step 5: Commit**

```bash
git add tests/test_architecture/__init__.py tests/test_architecture/test_import_contracts.py
git commit -m "test: check import-linter contracts in pytest"
```

### Task 3: docs sync

**Files:**
- Modify: `AGENTS.md` (Common commands block, "Tests mirror `src/`" bullet)
- Modify: `README.md` (development commands block)
- Modify: `docs/architecture/overview.md` ("Dependency direction" section)

**Interfaces:**
- Consumes: Task 1's config and Task 2's test path.
- Produces: nothing consumed by other tasks.

- [ ] **Step 1: AGENTS.md - Common commands block**

In the commands code block, replace the line

```bash
uv run pytest                  # run tests
```

with

```bash
uv run pytest                  # run tests, incl. import-linter architecture contracts
uv run lint-imports            # check architecture contracts only
```

- [ ] **Step 2: AGENTS.md - tests bullet**

In the "**Tests mirror `src/`.**" bullet, append after `run `uv run pytest` before considering work done.` the sentence:
`The suite includes the architecture contract check (tests/test_architecture/).`

- [ ] **Step 3: README.md - development block**

In the "For development on jforge" code block, after the `uv run pytest` line add:

```bash
uv run lint-imports      # check architecture contracts (runs in pytest too)
```

- [ ] **Step 4: overview.md - enforcement note**

In the "### Dependency direction" section, after the paragraph ending with "...must never import from `cli`, `service`, `repository`, `template`, or `plugins`." append:

`The layering is enforced by an import-linter `layers` contract in `pyproject.toml` (`[tool.importlinter]`), checked by `tests/test_architecture/test_import_contracts.py` as part of the pytest suite; `uv run lint-imports` checks it standalone.`

- [ ] **Step 5: Run the full suite**

Run: `uv run pytest`
Expected: all pass (docs changes cannot break tests, but verify anyway).

- [ ] **Step 6: Commit**

```bash
git add AGENTS.md README.md docs/architecture/overview.md
git commit -m "docs: describe architecture contract checks"
```
