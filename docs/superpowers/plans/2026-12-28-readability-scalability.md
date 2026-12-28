# Readability & Scalability Improvements Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement the approved P1/P2 improvements: a root domain-exception base with uniform naming, CLI-wide exception handling instead of hand-maintained tuples, a CLI composition root, filled pyproject metadata (MIT), test-coverage/CI/pre-commit tooling, and the missing service-layer architecture doc.

**Architecture:** All changes stay inside the existing layered architecture. The exception base becomes a new foundation element (`exceptions/`), the composition root a new presentation-layer module (`cli/dependencies.py`). No layer-boundary changes; import-linter layers contract untouched.

**Tech Stack:** Python 3.14, typer, pydantic v2, pytest, import-linter, ruff, basedpyright, uv.

**Spec:** Approved "давай всё внедрим" scope from the 2026-12-28 structure-analysis session (P1.1, P1.2, P1.3-rest, P2.4, P2.5, P2.6). P3 watch-items are explicitly out of scope. basedpyright error cleanup is out of scope (handled by a parallel session).

## Global Constraints

- **Execution gate (PASSED 2026-12-28):** parallel WIP landed (commits 892a49d, 4dca1dc, a9ad5ef). Baseline: pytest green, lint-imports KEPT, ruff check/format clean, basedpyright `0 errors`, ty clean. Neighbor left `docs/architecture/templates.md` modified — do not touch or commit it.
- Every **touched** file ends at **0 basedpyright errors and 0 warnings** (editing discipline); repo-wide CLI gate stays at **0 errors** (warnings allowed, `failOnWarnings: false`).
- `uv run ty check` stays green after every task.
- `uv run ruff check .` and `uv run ruff format --check .` stay clean after every task.
- `uv run pytest` (includes architecture contracts) and `uv run lint-imports` stay green after every task. (pytest and lint-imports are NOT pre-commit hooks — run them manually per task.)
- **Never `git add -A` at the repo root** — the neighbor's modified `docs/architecture/templates.md` must not be swept into our commits. Stage explicit paths per task.
- User-facing strings Russian; identifiers and code comments English.
- Exceptions: one class per file, re-exported from the domain `__init__.py` with `__all__`; messages Russian.
- Conventional Commits: `feat:`, `fix:`, `test:`, `docs:`, `chore:`, `refactor:`.
- Do not touch `docs/superpowers/plans|specs` archives (ruff `include` already excludes them from formatting).
- Line length 100 (ruff).

## Review Focus

1. **Renamed exceptions must keep identical `str()` messages** — CLI error output is user-facing Russian text; a drift breaks UX silently. Pinned: existing error-path tests in `tests/test_cli/test_create.py`, `test_repo.py`, `test_trust.py` assert messages (Task 2 runs them).
2. **`except JForgeException` must not swallow non-domain errors** — `KeyboardInterrupt` (questionary cancel) still prints «Отменено» with exit code 1, and unexpected bugs still surface as tracebacks, never as a silent exit 1. Pinned: new test in Task 3.
3. **The base-class contract must catch future exceptions** — a new domain exception file that forgets to inherit from the base must fail the suite. Pinned: package-walking architecture test in Task 1.
4. **Composition root must preserve `TrustManager` data-dir semantics** — `trust.json` still lives in `LocalConfigManager().data_dir`, one `config_manager` instance per command invocation. Pinned: wiring test in Task 4 + existing `tests/test_config/test_trust.py`.
5. **Metadata change must keep the package buildable** — after editing `[project]`, `uv run python -m jforge.main --help` (or `uv run jforge --help`) still works. Pinned: verification step in Task 5.

---

### Task 1: Root exception base `JForgeException`

**Files:**
- Create: `src/jforge/exceptions/base.py`
- Modify: all 31 files in `src/jforge/exceptions/{manifest,plugins,prompt,repository,template}/*.py` (base classes), each domain `__init__.py` (re-export base), `src/jforge/exceptions/__init__.py`
- Test: `tests/test_architecture/test_exception_base.py`
- Modify: `docs/architecture/conventions.md` (exceptions section: base rule)

**Interfaces:**
- Produces: `JForgeException(Exception)` in `jforge.exceptions.base`, re-exported from `jforge.exceptions` — every later task imports `from jforge.exceptions import JForgeException`.

- [ ] **Step 1: Write the failing architecture test** — walk `jforge/exceptions` with `pkgutil`; for every class defined in its modules assert `issubclass(cls, JForgeException)`; assert no domain exception inherits `ValueError`/`RuntimeError` directly.
- [ ] **Step 2: Run it — expect FAIL** (`uv run pytest tests/test_architecture/test_exception_base.py -q`)
- [ ] **Step 3: Create `JForgeException(Exception)`** in `base.py` (docstring: root of all jforge domain exceptions; re-export from `exceptions/__init__.py`).
- [ ] **Step 4: Rebase all 31 exception classes** onto `JForgeException` (replace `Exception`/`ValueError`/`RuntimeError` bases). Grep `except (ValueError|RuntimeError)|except ValueError|except RuntimeError` in `src/` and `tests/` and update any catcher that relied on the old base to catch `JForgeException` or the specific class.
- [ ] **Step 5: Run the new test + full suite — expect PASS** (`uv run pytest -q`)
- [ ] **Step 6: Update `conventions.md`** exceptions section: every domain exception inherits `JForgeException`.
- [ ] **Step 7: Lint + types + commit**
  ```bash
  uv run ruff format src tests && uv run ruff check . && uv run basedpyright && uv run ty check
  git add src/jforge/exceptions tests/test_architecture/test_exception_base.py docs/architecture/conventions.md
  git commit -m "feat: introduce JForgeException root base for domain exceptions"
  ```

### Task 2: Normalize exception naming to `*Exception`

**Files:**
- Rename: `src/jforge/exceptions/repository/repository_already_exists.py` → `repository_already_exists_exception.py`; `repository_not_found.py` → `repository_not_found_exception.py`; `template_source_not_found.py` → `template_source_not_found_exception.py`; `src/jforge/exceptions/prompt/invalid_repository_url.py` → `invalid_repository_url_exception.py`; `prompt_cancelled.py` → `prompt_cancelled_exception.py`
- Modify: the renamed classes (`InvalidRepositoryUrl` → `InvalidRepositoryUrlException`, `RepositoryNotFound` → `RepositoryNotFoundException`, `RepositoryAlreadyExists` → `RepositoryAlreadyExistsException`, `PromptCancelled` → `PromptCancelledException`, `TemplateSourceNotFound` → `TemplateSourceNotFoundException`), domain `__init__.py` re-exports/`__all__`, every importer (grep-driven: `src/`, `tests/`)
- Modify: `docs/architecture/conventions.md` (naming: suffix `Exception` mandatory; filename `*_exception.py`)

**Interfaces:**
- Produces: final public exception names consumed by Task 3's simplified CLI catch (no tuple enumerations remain anywhere).

- [ ] **Step 1: Rename files with `git mv`** (keeps history).
- [ ] **Step 2: Rename classes + update all imports/usages** (`grep -rn` old names in `src/` and `tests/`; messages unchanged).
- [ ] **Step 3: Run full suite — expect PASS** (error-path tests prove messages unchanged: `uv run pytest tests/test_cli -q` then `uv run pytest -q`)
- [ ] **Step 4: Update conventions.md** naming rule.
- [ ] **Step 5: Lint + types + commit**
  ```bash
  uv run ruff format src tests && uv run ruff check . && uv run basedpyright && uv run ty check
  git add src tests docs/architecture/conventions.md
  git commit -m "refactor: normalize exception names to the Exception suffix"
  ```

### Task 3: CLI-wide exception handling

**Files:**
- Modify: `src/jforge/cli/commands/create.py` (drop `_DOMAIN_EXCEPTIONS` tuple, lines ~58-86, and the per-domain exception imports), `src/jforge/cli/commands/repo.py`, `src/jforge/cli/commands/trust.py` (replace any per-domain catches with `JForgeException`)
- Test: `tests/test_cli/test_create.py` (extend)

**Interfaces:**
- Consumes: `JForgeException` (Task 1).
- Produces: command bodies catching exactly `JForgeException` → `typer.echo(str(exc))` + `typer.Exit(1)`; `KeyboardInterrupt` branch unchanged («Отменено», exit 1).

- [ ] **Step 1: Write the failing tests**: (a) an unexpected non-domain error (e.g. `RuntimeError`) inside the command flow is NOT converted to exit 1 — it propagates; (b) a domain exception still prints its message and exits 1.
- [ ] **Step 2: Run — expect FAIL** (`uv run pytest tests/test_cli/test_create.py -q`)
- [ ] **Step 3: Replace the tuple with a single `except JForgeException as exc`** in `create.py`; simplify `repo.py`/`trust.py` the same way where they enumerate domain exceptions.
- [ ] **Step 4: Run full suite — expect PASS** (`uv run pytest -q`; all existing error-path tests must pass unchanged — messages and exit codes preserved)
- [ ] **Step 5: Lint + types + commit**
  ```bash
  uv run ruff format src tests && uv run ruff check . && uv run basedpyright && uv run ty check
  git add src/jforge/cli tests/test_cli
  git commit -m "refactor: catch JForgeException in CLI commands instead of per-domain tuples"
  ```

### Task 4: CLI composition root

**Files:**
- Create: `src/jforge/cli/dependencies.py`
- Modify: `src/jforge/cli/commands/create.py`, `src/jforge/cli/commands/repo.py`, `src/jforge/cli/commands/trust.py`, `src/jforge/cli/prompts/repository/git_repository_prompt.py` (default `config_manager`)
- Test: `tests/test_cli/test_dependencies.py`

**Interfaces:**
- Produces:
  - `build_config_manager() -> LocalConfigManager`
  - `@dataclass class Dependencies:` with fields `config_manager: LocalConfigManager`, `repository_manager: RepositoryManager`, `generation_service: GenerationService`, `trust_manager: TrustManager`, `plugin_runner: PluginRunner`
  - `build_dependencies() -> Dependencies` — wires: `RepositoryManager(config_manager)`, `GenerationService(repository_manager)`, `TrustManager(config_manager.data_dir)`, `PluginRunner(PluginRuntime(), trust_manager, consent=ask_consent)`
- Commands call `deps = build_dependencies()` and use the fields; the prompt's default becomes `build_config_manager()`.

- [ ] **Step 1: Write the failing wiring test**: `build_dependencies()` returns a `Dependencies` whose `repository_manager` is the same object `generation_service.repository_manager` wraps; `trust_manager` reads the same `data_dir` as `config_manager`; `plugin_runner` is a `PluginRunner`.
- [ ] **Step 2: Run — expect FAIL** (`uv run pytest tests/test_cli/test_dependencies.py -q`)
- [ ] **Step 3: Implement `dependencies.py`** and switch the four call sites to it (each command keeps a single `build_dependencies()`/`build_config_manager()` call; behavior identical).
- [ ] **Step 4: Run full suite — expect PASS** (`uv run pytest -q`)
- [ ] **Step 5: Lint + types + commit**
  ```bash
  uv run ruff format src tests && uv run ruff check . && uv run basedpyright && uv run ty check
  git add src/jforge/cli tests/test_cli
  git commit -m "refactor: add cli composition root for manager wiring"
  ```

### Task 5: pyproject metadata + MIT license

**Files:**
- Modify: `pyproject.toml` `[project]` (description, `license = "MIT"`, classifiers)
- Create: `LICENSE` (standard MIT text, copyright line `Copyright (c) 2026 kiortir`)

**Interfaces:**
- Produces: final `[project]` metadata; no code consumes it (Task 6's CI re-verifies the build).

- [ ] **Step 1: Edit metadata**: `description = "Bootstrap new projects from ready-made templates"`; `license = "MIT"` (PEP 639 SPDX string); classifiers: `Development Status :: 3 - Alpha`, `Environment :: Console`, `Intended Audience :: Developers`, `Programming Language :: Python :: 3 :: Only`, `Topic :: Software Development :: Code Generators`.
- [ ] **Step 2: Create `LICENSE`** with the MIT text.
- [ ] **Step 3: Verify the build still works**: `uv sync` then `uv run jforge --help` — no errors.
- [ ] **Step 4: Commit**
  ```bash
  git add pyproject.toml LICENSE uv.lock && git commit -m "chore: fill project metadata and add MIT license"
  ```

### Task 6: pytest-cov, CI workflow

**Files:**
- Modify: `pyproject.toml` (`pytest-cov` in dev group; `[tool.coverage.run] source = ["src/jforge"]`, `[tool.coverage.report]` show_missing), `AGENTS.md` (add `uv run pytest --cov` to Common commands)
- Create: `.github/workflows/ci.yml`

Note: `.pre-commit-config.yaml` already exists (neighbor commit 892a49d; hooks: ruff imports-fix/check-fix/format, ty check, basedpyright, builtin-shadowing) — do not recreate or modify it.

**Interfaces:**
- Consumes: nothing from other tasks. CI mirrors the AGENTS.md command list verbatim.

- [ ] **Step 1: Add pytest-cov + coverage config** (`uv sync` after edit); verify `uv run pytest -q` still passes unchanged and `uv run pytest --cov -q` produces a report.
- [ ] **Step 2: Create `.github/workflows/ci.yml`**: on push/PR — `astral-sh/setup-uv`, `uv sync`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run basedpyright`, `uv run ty check`, `uv run lint-imports`, `uv run pytest -q`. (No git remote yet — the workflow stays dormant until the repo is pushed to GitHub; note that in the commit body.)
- [ ] **Step 3: Update AGENTS.md** Common commands with `uv run pytest --cov`.
- [ ] **Step 4: Verify all local gates at once**: `uv run pre-commit run --all-files`.
- [ ] **Step 5: Commit**
  ```bash
  git add pyproject.toml uv.lock .github AGENTS.md
  git commit -m "chore: add pytest-cov and CI workflow"
  ```

### Task 7: `docs/architecture/service.md`

**Files:**
- Create: `docs/architecture/service.md`
- Modify: `docs/architecture/overview.md` (link service.md from the `service/` responsibilities row), `docs/architecture/cli.md` (mention `cli/dependencies.py` composition root)

**Interfaces:**
- Consumes: final code state of Tasks 1-4 (documents reality, no code).

- [ ] **Step 1: Write `service.md`** following the house style of `repositories.md`/`templates.md`: `GenerationService` responsibilities and the resolution order (computed → `when` gating → maven, `--set` pins skip fetch), `RepositoryManager` (add/remove/lookup, identity dedup pointer to repositories.md), and the `cli/dependencies.py` composition-root wiring diagram.
- [ ] **Step 2: Cross-link** from overview.md and cli.md.
- [ ] **Step 3: Commit**
  ```bash
  git add docs && git commit -m "docs: describe the service layer and CLI composition root"
  ```

---

**Final verification (after Task 7):** `uv run pytest && uv run lint-imports && uv run ruff check . && uv run ruff format --check . && uv run basedpyright && uv run ty check` — all green, 0 basedpyright errors.
