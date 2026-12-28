# Git-Only Template Sources Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reduce jforge's template-source machinery to a single git provider driven by the user's system `git` CLI: `jforge create --template <git-url>[#branch]` with no registration, no keyring, no local provider, plus a `jforge cache` command group.

**Architecture:** The git transport becomes `subprocess.run(["git", ...])` so credential helpers, ssh-agent and `.ssh/config` work as the user configured them; the whole auth/registration layer (repo commands, prompts, RepositoryManager, keyring, auth DTOs, local provider, config.json) is deleted. Cache entries under `<data_dir>/git/<uuid5>` stay, gain a marker file `<cache>/.git/jforge/meta.json`, and become manageable via `jforge cache list/clean`.

**Tech Stack:** Python 3.14, typer, pydantic v2, platformdirs, loguru, pytest/uv; system `git` (new runtime + test prerequisite; pygit2 and keyring are removed).

**Spec:** `docs/superpowers/specs/2026-12-28-git-only-template-sources-design.md`

## Global Constraints

- Transport is the system `git` CLI via `subprocess` only; after Task 4 no `pygit2` or `keyring` import may remain in `src/` or `tests/`.
- User-facing strings (typer.echo, exception messages) are Russian; log messages are English (current git_.py style); identifiers and comments are English.
- Exact Russian copy (pin verbatim):
  - `InvalidTemplateSourceException`: `'{arg}' не является git URL`
  - `RepositoryCloneException`: `Не удалось клонировать репозиторий: {url}` + `\n{detail}` when detail is set; `detail="git не найден в PATH"` when the binary is missing.
  - `RepositoryRefreshException`: `Не удалось обновить кэш репозитория: {path}` + `\n{detail}` when set.
  - `cache list` empty: `Кэш пуст`; entry line: `{id}  {url|'-'}{#branch}  {size}` (space-separated, `#branch` appended only when branch is not None, size via `_format_size`).
  - `cache clean` (all): `Кэш очищен (удалено записей: {n})`; with key success: `Удалено записей: {n}`; key not found: `Записи не найдены: {key}` + exit 1. No confirmation prompt.
  - `main.py` cache group: `name="cache", help="Управлять кэшем шаблонов"`.
- Cache id: `uuid5(NAMESPACE_URL, url)` or `uuid5(NAMESPACE_URL, f"{url}#{branch}")` (identity string `git|{url}|{branch-or-None}` unchanged — TrustStore compatibility).
- Cache marker: `<cache>/.git/jforge/meta.json`, JSON `{"url": str, "branch": str | null}`; inside `.git` so the temp copy (which ignores `.git`) never serves it.
- Missing branch on a reachable remote is a hard error (`RepositoryCloneException` with git's stderr tail); an existing cache entry with a failed refresh still serves its saved copy (warning only, English message `Failed to refresh repository cache {url}; using the saved cache`).
- Marker is backfilled after a successful refresh of a markerless (legacy) cache entry; no data migration anywhere (`config.json` registrations and old UUIDv7 cache entries are simply discarded).
- Cache deletion must survive read-only git objects on Windows (`os.chmod(stat.S_IWRITE)` + retry, pattern from the old `impl/local.py`).
- Gates per task: `uv run pytest` green before each commit; `uv run ruff check .` and `uv run basedpyright` clean (touched files 0 errors / 0 warnings); Conventional Commits.

## Review Focus

1. URL ending in `#` or containing a bare `#` fragment — must raise `InvalidTemplateSourceException` / count as unknown key, not crash or silently drop the fragment. Pinned: Task 1 `test_split_empty_branch_raises`, Task 3 `test_resolve_empty_branch_raises`, Task 6 `test_clean_one_unknown_key_returns_zero`.
2. `git` binary missing from PATH — must surface as `RepositoryCloneException` with `git не найден в PATH`, never a raw traceback. Pinned: Task 4 `test_clone_git_missing_raises_with_russian_detail`.
3. Corrupt or missing cache marker (`meta.json` unparseable) — `read_marker` returns None; entry still listed (url column `-`), cleanable by id, and not matched by bare-URL cascade. Pinned: Task 6 `test_list_markerless_entry_shows_dash` and `test_clean_one_by_id_removes_markerless_entry`.
4. Branch names containing `/` (`feature/x`) — parsing after `#` and `clone --branch feature/x` must both work. Pinned: Task 1 `test_split_branch_with_slash`, Task 4 `test_clone_branch_with_slash_checks_out`.
5. Read-only files inside a cache entry (git objects on Windows) — `cache clean` must not leave junk behind. Pinned: Task 6 `test_clean_all_removes_readonly_files`.

---

### Task 1: URL#branch parsing and cache id helpers

**Files:**
- Create: `src/jforge/service/cache.py`
- Test: `tests/test_service/test_cache.py`

**Interfaces:**
- Consumes: nothing new.
- Produces (used by Tasks 3 and 6):
  - `split_url_branch(arg: str) -> tuple[str, str | None]` — splits on the **last** `#`; no `#` → `(arg, None)`; empty branch after `#` → raises `ValueError`.
  - `git_cache_id(url: str, branch: str | None = None) -> UUID` — `uuid5(NAMESPACE_URL, url)` or `uuid5(NAMESPACE_URL, f"{url}#{branch}")`.

- [ ] **Step 1: Write the failing tests** in `tests/test_service/test_cache.py`

```python
from uuid import NAMESPACE_URL, uuid5

import pytest

from jforge.service.cache import git_cache_id, split_url_branch


def test_split_url_without_branch() -> None:
    assert split_url_branch("https://host/repo.git") == ("https://host/repo.git", None)


def test_split_url_with_branch() -> None:
    assert split_url_branch("https://host/repo.git#dev") == ("https://host/repo.git", "dev")


def test_split_scp_like_with_branch() -> None:
    assert split_url_branch("git@host:user/repo.git#feature/x") == (
        "git@host:user/repo.git",
        "feature/x",
    )


def test_split_branch_with_slash() -> None:
    assert split_url_branch("https://host/repo.git#feature/x") == (
        "https://host/repo.git",
        "feature/x",
    )


def test_split_empty_branch_raises() -> None:
    with pytest.raises(ValueError):
        split_url_branch("https://host/repo.git#")


def test_git_cache_id_is_uuid5_of_identity() -> None:
    url = "https://host/repo.git"
    assert git_cache_id(url) == uuid5(NAMESPACE_URL, url)
    assert git_cache_id(url, "dev") == uuid5(NAMESPACE_URL, f"{url}#dev")


def test_git_cache_id_branch_varies() -> None:
    assert git_cache_id("https://host/r.git") != git_cache_id("https://host/r.git", "dev")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_service/test_cache.py -v`
Expected: FAIL with `ModuleNotFoundError: jforge.service.cache`

- [ ] **Step 3: Implement both functions in `src/jforge/service/cache.py`**

Module docstring: cache-namespace helpers shared by resolution and cache management. `split_url_branch` uses `arg.rsplit("#", 1)`; raises `ValueError` when the branch part is empty. Keep imports minimal (`uuid`).

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_service/test_cache.py -v`
Expected: PASS (7 tests)

- [ ] **Step 5: Gates + commit**

Run: `uv run pytest && uv run ruff check . && uv run basedpyright`
Expected: all green

```bash
git add src/jforge/service/cache.py tests/test_service/test_cache.py
git commit -m "feat: add url#branch parsing and cache id helpers"
```

---

### Task 2: Remove template repository registration

**Files:**
- Delete: `src/jforge/cli/commands/repo.py`, `src/jforge/cli/prompts/repository/` (entire tree incl. `auth/`), `src/jforge/service/repository_manager.py`, `src/jforge/exceptions/prompt/invalid_repository_url_exception.py`
- Modify: `src/jforge/service/generation.py` (drop ctor + `get_registered`), `src/jforge/cli/dependencies.py` (drop `RepositoryManager`), `src/jforge/main.py:3,8` (drop repo wiring), `src/jforge/cli/commands/create.py` (template becomes required positional), `src/jforge/exceptions/prompt/__init__.py` (drop export)
- Test: rewrite `tests/test_cli/test_dependencies.py`; update `tests/test_service/test_generation.py`, `tests/test_cli/test_create.py`; delete `tests/test_cli/test_repo.py`, `tests/test_cli/test_prompts/test_repository/` (entire tree)

**Interfaces:**
- Consumes: Task 1 (nothing yet in this task's code paths).
- Produces:
  - `GenerationService()` — **no-arg** constructor; `get_registered` removed; `resolve_template_meta(arg: str) -> RepositoryMeta` unchanged this task.
  - `Dependencies` dataclass: fields `config_manager: LocalConfigManager`, `generation_service: GenerationService`, `trust_manager: TrustManager`, `plugin_runner: PluginRunner` (repository_manager gone); `build_config_manager()` unchanged.
  - `create(template: str, dest: Path | None = None, set_values: list[str] | None = None, trust: bool | None = None) -> None` — `template` required positional (no default, no fallback prompt).

- [ ] **Step 1: Update the wiring tests** in `tests/test_cli/test_dependencies.py`

Assert: `build_dependencies()` returns `Dependencies` with `isinstance` checks for `LocalConfigManager`, `GenerationService`, `TrustManager`, `PluginRunner`; `deps.trust_manager.data_dir == deps.config_manager.data_dir`; frozen dataclass raises on setattr. No `repository_manager` references remain. Keep the `config_dir` fixture (monkeypatch `jforge.config.local_config.user_data_dir`).

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/test_cli/test_dependencies.py -v`
Expected: FAIL (`Dependencies` still has `repository_manager` / `GenerationService` still requires an argument)

- [ ] **Step 3: Implement the removals**

- `generation.py`: delete `RepositoryManager` import, `__init__`, `get_registered`, `self.repository_manager`; class becomes no-ctor.
- `dependencies.py`: delete `RepositoryManager` import, `repository_manager` field and wiring; `generation_service=GenerationService()`.
- Delete the four files/dirs listed above; remove `InvalidRepositoryUrlException` from `exceptions/prompt/__init__.py`.
- `main.py`: drop `repo` import and its `add_typer` line.
- `create.py`: drop `select_registered_repository` import, `_NO_REGISTERED_MESSAGE`, `_resolve_meta`; signature `template: str` (required positional, help `"Путь к шаблону или git URL"` — option help changes in Task 3); body calls `service.resolve_template_meta(template)` directly inside the existing try.

- [ ] **Step 4: Update / delete the affected tests**

- Delete `tests/test_cli/test_repo.py` and `tests/test_cli/test_prompts/test_repository/` entirely.
- `tests/test_service/test_generation.py`: fixture becomes `return GenerationService()` (drop `RepositoryManager`, keep the `user_data_dir` monkeypatch — still used by local resolve); delete `test_get_registered_round_trip`.
- `tests/test_cli/test_create.py`: delete `test_create_from_registered_repository`; rewrite `test_create_dest_prompt_cancelled` — no registered repo; invoke `["create", str(template)]` with `questionary.path` monkeypatched to raise `KeyboardInterrupt` → exit 1, `Отменено` in output; replace `test_create_without_template_and_no_registered` with `test_create_template_argument_is_required`: invoke `["create", str(tmp_path / "dest")]` → `result.exit_code != 0`; remove the `TemplateSourceNotFoundException` and `RepositoryBranchCheckoutException` entries from `_DOMAIN_EXCEPTION_CASES` (their files die in Tasks 4/5, but the create paths that raised them are gone now).

- [ ] **Step 5: Run tests to verify they pass**

Run: `uv run pytest -v`
Expected: PASS (whole suite; local-folder create flows still work — local provider is untouched this task)

- [ ] **Step 6: Gates + commit**

Run: `uv run ruff check . && uv run basedpyright`
Expected: clean

```bash
git add -A
git commit -m "refactor: remove template repository registration"
```

---

### Task 3: Git-only resolution and the --template option

**Files:**
- Modify: `src/jforge/service/generation.py` (resolve git-only; drop `ensure_dest_not_in_source`), `src/jforge/cli/commands/create.py` (`--template` option), delete `src/jforge/exceptions/template/destination_inside_template_source_exception.py`, modify `src/jforge/exceptions/template/__init__.py`
- Create: `tests/conftest.py` (git CLI fixtures)
- Test: rewrite the resolve section of `tests/test_service/test_generation.py`; update `tests/test_cli/test_create.py`

**Interfaces:**
- Consumes: `split_url_branch`, `git_cache_id` (Task 1); `GenerationService()` (Task 2).
- Produces:
  - `GenerationService.resolve_template_meta(self, arg: str) -> GitRepositoryMeta` — raises `InvalidTemplateSourceException(arg)` when the part before `#` is not a git URL or the branch part is empty; id = `git_cache_id(url, branch)`.
  - create signature: `template: Annotated[str, typer.Option("--template", help="Git URL шаблона, опционально url#branch")]`.
  - conftest fixtures (used again by Tasks 4 and 6): `run_git(*args: str, cwd: Path | None = None) -> None` (subprocess, check=True), `make_bare_remote(work: Path, bare: Path, files: dict[str, str], branch: str = "main") -> None` (git init `-b` + commit files + `clone --bare`), `commit_and_push(clone_dir: Path, rel: str, content: str, message: str) -> None` (runs inside a clone of the bare remote — the caller first creates it with `run_git("clone", str(bare), str(clone_dir))`; append file, commit, `git push`).

- [ ] **Step 1: Write the git CLI fixtures** in a new `tests/conftest.py`

Fixtures return plain callables; all git calls go through `subprocess.run(["git", *args], capture_output=True, text=True, check=True, cwd=cwd)`; commits use `-c user.name=tester -c user.email=tester@example.com`. No pygit2 anywhere.

- [ ] **Step 2: Rewrite the resolve tests** in `tests/test_service/test_generation.py`

Keep the `service` fixture as `GenerationService()` (drop the monkeypatch — no data_dir needed anymore). Delete `test_resolve_local_folder`, `test_resolve_local_folder_uses_deterministic_id`, `test_resolve_dir_check_precedes_url_check`, all `ensure_dest_*` tests. Add/keep:

```python
@pytest.mark.parametrize(
    ("arg", "url", "branch"),
    [
        ("https://host/repo.git", "https://host/repo.git", None),
        ("git@host:user/repo.git", "git@host:user/repo.git", None),
        ("user@host:repo.git", "user@host:repo.git", None),
        ("https://host/repo.git#dev", "https://host/repo.git", "dev"),
        ("https://host/repo.git#feature/x", "https://host/repo.git", "feature/x"),
    ],
)
def test_resolve_git_url_and_branch(service, arg, url, branch) -> None:
    meta = service.resolve_template_meta(arg)
    assert isinstance(meta, GitRepositoryMeta)
    assert meta.url == url and meta.branch == branch
    assert meta.id == git_cache_id(url, branch)


def test_resolve_rejects_existing_folder(service, tmp_path) -> None:
    folder = tmp_path / "tpl"; folder.mkdir()
    with pytest.raises(InvalidTemplateSourceException):
        service.resolve_template_meta(str(folder))


def test_resolve_empty_branch_raises(service) -> None:
    with pytest.raises(InvalidTemplateSourceException):
        service.resolve_template_meta("https://host/repo.git#")


def test_resolve_non_url_raises(service) -> None:
    with pytest.raises(InvalidTemplateSourceException):
        service.resolve_template_meta("not-a-url")
```

Keep `test_resolve_git_url_uses_deterministic_id` semantics inside the parametrized test (delete the standalone one), and keep all non-resolve tests (`get_variable_specs`, `resolve_values*`, `generate*`, `test_generate_non_empty_dest_raises`) unchanged.

- [ ] **Step 3: Run to verify failure**

Run: `uv run pytest tests/test_service/test_generation.py -v`
Expected: FAIL (local folders still resolve; `resolve_template_meta` returns union type)

- [ ] **Step 4: Implement git-only resolve** in `src/jforge/service/generation.py`

- Imports: add `from jforge.service.cache import git_cache_id, split_url_branch`; drop `LocalRepositoryMeta`, `RepositoryMeta`, `DestinationInsideTemplateSourceException`, `Path`-dir usage from resolve.
- `resolve_template_meta`: `try: url, branch = split_url_branch(arg) except ValueError: raise InvalidTemplateSourceException(arg) from None`; `if not _looks_like_git_url(url): raise InvalidTemplateSourceException(arg)`; return `GitRepositoryMeta(id=git_cache_id(url, branch), url=url, branch=branch)`.
- Delete `ensure_dest_not_in_source`, `_direct_source_id`, `_git_source_identity`; keep `_URL_SCHEMES`, `_SCP_LIKE_URL`, `_looks_like_git_url` and everything else.
- Delete `destination_inside_template_source_exception.py` and its export line in `exceptions/template/__init__.py`.

- [ ] **Step 5: Switch create to the --template option** in `src/jforge/cli/commands/create.py`

`template: Annotated[str, typer.Option("--template", help="Git URL шаблона, опционально url#branch")]`; drop the `ensure_dest_not_in_source` call (the guard dies with local sources); `deps.config_manager.data_dir` stays.

- [ ] **Step 6: Update tests/test_cli/test_create.py to git sources**

- Replace the `template` folder fixture usage: add a fixture that calls `make_bare_remote` with the same manifest/src files and yields the bare path; every `["create", str(template), ...]` argv becomes `["create", "--template", str(bare), ...]` (keep `--set`/trust flags).
- `test_direct_creates_reuse_single_cache_entry_and_refresh`: first create from bare; then `commit_and_push` an updated file to the bare remote (needs a work clone — `make_bare_remote` also yields/creates a work dir clone of the bare for pushes); second create from the same `--template` URL serves the updated content; assert `len(list((config_dir / "git").iterdir())) == 1`.
- Delete `test_create_dest_inside_source_rejected_and_source_untouched`, `test_create_dest_equal_to_source_rejected_and_source_untouched`, and the `DestinationInsideTemplateSourceException` entry in `_DOMAIN_EXCEPTION_CASES`.
- `test_create_unresolvable_template_source`: args `["create", "--template", str(tmp_path / "missing-template"), str(tmp_path / "dest")]`; assert exit 1 and `"не является git URL"` in output.
- Plugin tests (`test_create_plugin_end_to_end`, `test_create_plugin_non_tty_aborts`, `test_post_hook_failure_keeps_project`, plugin-exception parametrized test): same argv change to `--template <bare>`.

- [ ] **Step 7: Run tests to verify they pass**

Run: `uv run pytest -v`
Expected: PASS

- [ ] **Step 8: Gates + commit**

Run: `uv run ruff check . && uv run basedpyright`
Expected: clean

```bash
git add -A
git commit -m "feat!: accept template sources only as git URLs via --template"
```

---

### Task 4: Git CLI subprocess transport with cache markers

**Files:**
- Modify: `src/jforge/git/client.py` (full rewrite), `src/jforge/repository/template/impl/git_.py` (drop pygit2/credentials/checkout; add marker helpers), `src/jforge/git/__init__.py` (export `GitClient` only), `src/jforge/exceptions/repository/repository_clone_exception.py` (add `detail`), `src/jforge/exceptions/repository/__init__.py` (add refresh export)
- Create: `src/jforge/exceptions/repository/repository_refresh_exception.py`
- Delete: `src/jforge/git/keyring.py`, `src/jforge/git/resolve.py`
- Test: rewrite `tests/test_git/test_client.py`, `tests/test_repository/test_git_.py`; delete `tests/test_git/test_keyring.py`, `tests/test_git/test_resolve.py`

**Interfaces:**
- Consumes: conftest git fixtures (Task 3); `GitRepositoryMeta` (unchanged).
- Produces:
  - `GitClient.clone(self, url: str, path: Path, branch: str | None = None) -> None` — `git clone [--branch B] url path`; nonzero exit or missing binary → `RepositoryCloneException(url, detail=stderr tail)`.
  - `GitClient.refresh(self, path: Path) -> None` — `git fetch origin` then `git reset --hard @{upstream}` in `path`; failure → `RepositoryRefreshException(path, detail=...)`.
  - Marker helpers in `git_.py` (module-level; service layer may import them in Task 6 — repository is below service in the layer contract): `marker_path(cache_path: Path) -> Path` (`cache/.git/jforge/meta.json`), `write_marker(cache_path: Path, url: str, branch: str | None) -> None`, `read_marker(cache_path: Path) -> tuple[str, str | None] | None` (None when missing or unparseable).
  - `RepositoryCloneException(url: str, detail: str | None = None)`, `RepositoryRefreshException(path: Path, detail: str | None = None)`.

- [ ] **Step 1: Rewrite tests/test_git/test_client.py**

Delete all pygit2/credentials/callback tests and network markers. New tests (bare remotes via conftest; no network):

- `test_clone_creates_repo_with_git_dir` — clone bare → path exists, `.git` exists.
- `test_clone_branch_checks_out_requested_branch` — bare with `dev` branch (`make_bare_remote(branch="dev")`); `clone(url, path, branch="dev")` → `run_git("rev-parse", "--abbrev-ref", "HEAD", cwd=path)` prints `dev`.
- `test_clone_branch_with_slash_checks_out` — branch `feature/x`.
- `test_clone_missing_remote_raises_clone_exception` — `pytest.raises(RepositoryCloneException)`; `excinfo.value.url == url`; `excinfo.value.detail` is truthy (git's stderr).
- `test_clone_git_missing_raises_with_russian_detail` — monkeypatch `jforge.git.client.subprocess.run` to raise `FileNotFoundError`; expect `RepositoryCloneException` with `"git не найден в PATH"` in message.
- `test_refresh_advances_to_new_remote_tip` — clone, `commit_and_push`, `refresh(path)` → HEAD moved (compare `rev-parse HEAD` before/after).
- `test_refresh_failure_raises_refresh_exception` — `refresh(tmp_path)` (no `.git`) → `pytest.raises(RepositoryRefreshException)`, `excinfo.value.path == tmp_path`.

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/test_git/test_client.py -v`
Expected: FAIL (current client is pygit2-based with `credentials` params)

- [ ] **Step 3: Implement the new GitClient** in `src/jforge/git/client.py`

Module-level `_run(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]` (`subprocess.run(["git", *args], capture_output=True, text=True)`), `_tail(text: str, limit: int = 500) -> str`. `clone` appends `["--branch", branch]` when branch; on `FileNotFoundError` → `RepositoryCloneException(url, detail="git не найден в PATH")`; on nonzero returncode → `RepositoryCloneException(url, detail=_tail(proc.stderr))`. `refresh` runs the two commands; nonzero → `RepositoryRefreshException(path, detail=_tail(proc.stderr))`.

- [ ] **Step 4: Exceptions** — add `detail` to `RepositoryCloneException` (message per Global Constraints; drop the `jforge repo add` hint); create `repository_refresh_exception.py`; export it from `exceptions/repository/__init__.py`.

- [ ] **Step 5: Rewrite git_.py**

- Remove pygit2 imports, `resolve_credentials`, `CredentialKeyring`, `_checkout_branch`, `credentials` plumbing; ctor unchanged (`meta, app_folder_path, cache_namespace="git", git_client=None`).
- `__enter__`: `self._refresh_cache()` then the unchanged temp-copy block.
- `_refresh_cache`: cache has `.git` → `try: self._git_client.refresh(cache_path)`; on success, if `read_marker(cache_path) is None` → `write_marker(cache_path, url, branch)` (legacy backfill); `except Exception:` → `logger.warning("Failed to refresh repository cache {url}; using the saved cache", url=...)`. No `.git` → remove stale dir if any, `self._git_client.clone(self.meta.url, cache_path, branch=self.meta.branch)`, `write_marker(...)`. Wrap clone: `except BaseException as exc:` remove partial dir; `if isinstance(exc, Exception) and not isinstance(exc, RepositoryCloneException): raise RepositoryCloneException(self.meta.url) from exc`; `raise`.
- Add the three marker helpers (Global Constraints: marker path/JSON shape).

- [ ] **Step 6: Rewrite tests/test_repository/test_git_.py**

Replace the pygit2 `remote`/`commit_file` fixtures with conftest fixtures (bare remote + `commit_and_push` through a work clone). Keep/rewrite:

- `test_first_entry_clones_into_cache_and_writes_marker` — template serves files; cache at `<data>/git/<meta.id>`; `read_marker(cache) == (str(bare), None)` and `marker_path(cache)` file exists.
- `test_first_entry_clones_requested_branch` — bare with `dev` branch, `meta.branch="dev"` → `dev.txt` served; marker branch `"dev"`.
- `test_second_entry_refreshes_without_reclone` — `GitClient` injected, `clone` wrapped in a `Mock(side_effect=client.clone)`; push new tip; second entry serves new content; `clone_mock.call_count == 1`.
- `test_offline_uses_cached_copy` — `client.refresh = Mock(side_effect=RuntimeError("network down"))` after first entry; second entry still serves.
- `test_cache_refresh_failure_logs_english_warning` — same monkeypatched-loguru pattern as today; asserts the exact message `Failed to refresh repository cache {url}; using the saved cache`.
- `test_marker_backfilled_after_refresh` — first entry (real), delete `meta.json`, second entry succeeds → marker restored with url/branch.
- `test_missing_branch_is_hard_error` — `meta.branch="absent"` on a reachable bare → `pytest.raises(RepositoryCloneException)`; partial cache dir cleaned.
- Keep (unchanged semantics): `test_clone_failure_raises`, `test_interrupted_clone_cleans_partial_cache_and_retry_succeeds` (stub clone writes partial file then raises `KeyboardInterrupt`), `test_cache_without_git_dir_is_recloned`, `test_temp_copy_has_no_git`, `test_exit_cleanup_failure_does_not_mask_body_exception`, `test_remove_path_removes_broken_symlink`.
- Delete: both `test_branch_checkout*`, `test_missing_remote_branch_warns_and_stays_on_head`, `test_existing_branch_moves_to_new_remote_tip` (branch moves now via `clone --branch` / `reset --hard @{upstream}`, covered above).

- [ ] **Step 7: Delete keyring/resolve and their tests** — remove `src/jforge/git/keyring.py`, `src/jforge/git/resolve.py`, `tests/test_git/test_keyring.py`, `tests/test_git/test_resolve.py`; `git/__init__.py` exports only `GitClient`. (`GitRepositoryMeta.auth` keeps referencing the auth DTO types until Task 5 — untouched, suite stays green.)

- [ ] **Step 8: Run tests to verify they pass**

Run: `uv run pytest -v`
Expected: PASS

- [ ] **Step 9: Gates + commit**

Run: `uv run ruff check . && uv run basedpyright`
Expected: clean

```bash
git add -A
git commit -m "refactor: switch git transport to git CLI subprocess with cache markers"
```

---

### Task 5: Slim DTOs and config to git-only metadata

**Files:**
- Modify: `src/jforge/dto/config/repository.py` (rewrite), `src/jforge/enums/repository/repository_type.py` (drop LOCAL), `src/jforge/repository/template/__init__.py` (drop Local export), `src/jforge/repository/template/factory.py` (single branch), `src/jforge/config/__init__.py`, `src/jforge/dto/config/__init__.py` (drop `LocalConfig`), `src/jforge/cli/dependencies.py` (`build_app_dirs`, `app_dirs` field), `src/jforge/cli/commands/trust.py`, `src/jforge/cli/commands/create.py` (`deps.app_dirs.data_dir`), `src/jforge/exceptions/repository/__init__.py` (drop deleted exports)
- Rename: `src/jforge/config/local_config.py` → `src/jforge/config/app_dirs.py` (class `AppDirs`)
- Delete: `src/jforge/repository/template/impl/local.py`, `src/jforge/dto/config/local_config.py`, `src/jforge/exceptions/repository/template_source_not_found_exception.py`
- Test: rewrite `tests/test_dto/test_repository.py`, `tests/test_repository/test_factory.py`; delete `tests/test_repository/test_local.py`, `tests/test_config/test_local_config.py`; create `tests/test_config/test_app_dirs.py`; update `tests/test_cli/test_dependencies.py`, `tests/test_cli/test_create.py` (counting fixture), `tests/test_cli/test_trust.py` (patch target)

**Interfaces:**
- Consumes: everything prior.
- Produces:
  - `GitRepositoryMeta(TemplateRepositoryMeta)` — fields `type: Literal[RepositoryTypeEnum.GIT]`, `url: str`, `branch: str | None = None`; `identity -> (self.type, self.url, self.branch)`; **no** `commit`, **no** `auth`. `identity_string` pins to `"git|{url}|None"` / `"git|{url}|{branch}"`. `RepositoryMeta` union, `SshCredentials`, `TokenCredentials`, `TokenAuthRef`, `GitAuthRef`, `GitCredentialsAdapter`, `LocalRepositoryMeta` all gone.
  - `AppDirs(app_name: str = "jforge")` with `data_dir -> Path` property (resolved once in `__init__` via `platformdirs.user_data_dir`, same as today).
  - `Dependencies`: fields `app_dirs: AppDirs`, `generation_service`, `trust_manager`, `plugin_runner`; `build_app_dirs() -> AppDirs`.

- [ ] **Step 1: Rewrite tests/test_dto/test_repository.py**

```python
from jforge.dto.config.repository import GitRepositoryMeta, TemplateRepositoryMeta


def test_git_meta_defaults() -> None:
    m = GitRepositoryMeta(url="https://x/y.git")
    assert m.branch is None and m.description == ""


def test_git_meta_identity_tuple() -> None:
    m = GitRepositoryMeta(url="https://x/y.git", branch="dev")
    assert m.identity == ("git", "https://x/y.git", "dev")


def test_identity_string_pins_trust_compatibility() -> None:
    bare = GitRepositoryMeta(url="https://x/y.git").identity_string
    branched = GitRepositoryMeta(url="https://x/y.git", branch="dev").identity_string
    assert bare == "git|https://x/y.git|None"
    assert branched == "git|https://x/y.git|dev"


def test_base_meta_has_no_git_fields() -> None:
    assert not hasattr(TemplateRepositoryMeta(), "url")
```

- [ ] **Step 2: Run to verify failure** — `uv run pytest tests/test_dto/test_repository.py -v` → FAIL (auth fields still exist, identity_string matches but old classes import auth types).

- [ ] **Step 3: Implement the DTO/config slim** — `repository.py` keeps only `TemplateRepositoryMeta` + `GitRepositoryMeta` (imports: `uuid`, `pydantic`, `RepositoryTypeEnum`); enums drop `LOCAL`; delete `impl/local.py`, `local_config` DTO + manager file; `config/app_dirs.py` gets `AppDirs` (ctor computes `self._dir = Path(user_data_dir(app_name))`, property returns it); update both `__init__` files; factory dispatches git-only, else `TypeError(f"Неизвестный тип репозитория: {type(meta).__name__}")` (cast in tests); delete `template_source_not_found_exception.py` and prune `exceptions/repository/__init__.py` to `RepositoryCloneException`, `RepositoryRefreshException`; `dependencies.py` renames to `build_app_dirs()`/`app_dirs`; `trust.py` uses `build_app_dirs().data_dir`; `create.py` uses `deps.app_dirs.data_dir`.

- [ ] **Step 4: Update the remaining tests**

- Delete `tests/test_repository/test_local.py`; rewrite `tests/test_repository/test_factory.py`: `test_factory_returns_git` (isinstance `GitTemplateRepository`) and `test_factory_rejects_unknown_meta` — pass a bare `TemplateRepositoryMeta()` instance (base matches no isinstance branch) → `pytest.raises(TypeError, match="Неизвестный тип репозитория")`.
- Delete `tests/test_config/test_local_config.py`; create `tests/test_config/test_app_dirs.py`: monkeypatch `jforge.config.app_dirs.user_data_dir` → `AppDirs().data_dir == tmp_path/"data"`.
- `tests/test_cli/test_dependencies.py`: `build_app_dirs`/`AppDirs` assertions, `deps.app_dirs.data_dir` shared with trust.
- `tests/test_cli/test_create.py`: `test_create_constructs_config_manager_once` → count `AppDirs` constructions (patch `dependencies_module.AppDirs`); `config_dir` fixture patch target → `jforge.config.app_dirs.user_data_dir`.
- `tests/test_cli/test_trust.py`: patch target → `jforge.config.app_dirs.user_data_dir`.
- `tests/test_service/test_generation.py`: imports of `LocalRepositoryMeta`/`RepositoryManager` are already gone from Task 2/3 — confirm no stale references.

- [ ] **Step 5: Run tests to verify they pass**

Run: `uv run pytest -v`
Expected: PASS

- [ ] **Step 6: Gates + commit**

Run: `uv run ruff check . && uv run basedpyright && uv run lint-imports`
Expected: clean (layer contract still satisfied: service → repository imports only, repository never imports service)

```bash
git add -A
git commit -m "refactor: slim DTOs and config to git-only template metadata"
```

---

### Task 6: The jforge cache command group

**Files:**
- Modify: `src/jforge/service/cache.py` (add `CacheEntry`, `CacheManager`), `src/jforge/main.py` (wire cache group)
- Create: `src/jforge/cli/commands/cache.py`
- Test: extend `tests/test_service/test_cache.py`; create `tests/test_cli/test_cache.py`

**Interfaces:**
- Consumes: `split_url_branch`, `git_cache_id` (Task 1); `marker_path`, `read_marker` from `jforge.repository.template.impl.git_` (Task 4; service → repository import is allowed).
- Produces:
  - `@dataclass(frozen=True) class CacheEntry: id: UUID; url: str | None; branch: str | None; size_bytes: int`
  - `class CacheManager: __init__(self, data_dir: Path)`; `list_entries(self) -> tuple[CacheEntry, ...]`; `clean_all(self) -> int`; `clean_one(self, key: str) -> int`.
  - CLI: `jforge cache list` and `jforge cache clean [KEY]` where KEY is a cache UUID, a bare git URL, or `url#branch`.
  - `clean_one` semantics: UUID key → that entry; `url#branch` → that branch entry; bare URL → the branchless entry **plus** every entry whose marker url equals the URL exactly; unknown/corrupt key → 0. Removal via `_rmtree_force` (symlink → unlink; dir → `shutil.rmtree(..., onexc=_remove_readonly_and_retry)`; file → unlink).

- [ ] **Step 1: Write CacheManager tests** (extend `tests/test_service/test_cache.py`)

Build fake cache entries without git: `CacheManager(tmp_path/"data")`, entry dir `tmp_path/"data"/"git"/str(git_cache_id(url, branch))` with `.git/jforge/meta.json` written via `write_marker` plus a junk file of known size. Tests:

- `test_list_entries_empty` → `()`
- `test_list_entries_reports_url_branch_and_size` — sizes sum files recursively (write 1024- and 10-byte files); marker read back.
- `test_list_markerless_entry_shows_dash` — dir without marker → `entry.url is None` (CLI renders `-`, pinned here at the data level).
- `test_clean_all_removes_everything_and_returns_count` — 2 entries → returns 2, namespace dir gone.
- `test_clean_all_removes_readonly_files` — `os.chmod(f, 0o444)` on a file → still removed (restore writable in cleanup if the platform keeps the file).
- `test_clean_one_by_id` / `test_clean_one_by_url_branch` / `test_clean_one_bare_url_cascades_default_and_branches` (bare url removes uuid5(url) **and** `url#dev`, `url#main` entries; unrelated url survives) / `test_clean_one_by_id_removes_markerless_entry` / `test_clean_one_unknown_key_returns_zero`.

- [ ] **Step 2: Run to verify failure** — `uv run pytest tests/test_service/test_cache.py -v` → FAIL (`CacheManager` undefined)

- [ ] **Step 3: Implement CacheManager** in `src/jforge/service/cache.py` per Interfaces; namespace directory is `data_dir / "git"`; `list_entries` iterates existing child directories, sizes via `rglob("*")` file stats, markers via `read_marker` (corrupt/missing → `url=None, branch=None`); `clean_all` returns the child-dir count before removal, 0 when the namespace dir is absent.

- [ ] **Step 4: Write CLI tests** in `tests/test_cli/test_cache.py`

CliRunner against `jforge.main.app`; seed the data dir the same way (monkeypatch `jforge.config.app_dirs.user_data_dir`):

- `test_cache_list_empty_outputs_кэш_пуст` — output `Кэш пуст`.
- `test_cache_list_shows_url_branch_and_size` — entry line contains the id, the url, `#dev`, and a size fragment.
- `test_cache_clean_all` — exit 0, `Кэш очищен (удалено записей: 2)` in output, namespace dir gone.
- `test_cache_clean_by_url_branch` — `["cache", "clean", f"{url}#dev"]` → `Удалено записей: 1`, only that entry gone.
- `test_cache_clean_unknown_key_exits_1` — `Записи не найдены: nope` in output, exit 1.

- [ ] **Step 5: Run to verify failure** — `uv run pytest tests/test_cli/test_cache.py -v` → FAIL (no cache command).

- [ ] **Step 6: Implement cli/commands/cache.py**

Module `app = typer.Typer()`; `@app.command("list")` prints `Кэш пуст` or one line per entry: `f"{entry.id}  {entry.url or '-'}{'#' + entry.branch if entry.branch else ''}  {_format_size(entry.size_bytes)}"`; `@app.command()` `clean(key: str | None = typer.Argument(None, help="ID кэша, git URL или url#branch"))` — None → `clean_all` + all-message; key → `clean_one`, 0 → `Записи не найдены: {key}` + `typer.Exit(1)`, else count message. `_format_size(nbytes: int) -> str`: `< 1024 → "{n} B"`, `< 1024**2 → KB`, else MB (one decimal for KB/MB). Wire into `main.py` (`app.add_typer(cache_app, name="cache", help="Управлять кэшем шаблонов")`).

- [ ] **Step 7: Run tests to verify they pass**

Run: `uv run pytest -v`
Expected: PASS

- [ ] **Step 8: Gates + commit**

Run: `uv run ruff check . && uv run basedpyright`
Expected: clean

```bash
git add src/jforge/service/cache.py src/jforge/cli/commands/cache.py src/jforge/main.py tests/test_service/test_cache.py tests/test_cli/test_cache.py
git commit -m "feat: add jforge cache command group"
```

---

### Task 7: Drop dependencies, update docs, full gates

**Files:**
- Modify: `pyproject.toml` (dependencies), `docs/architecture/repositories.md`, `docs/architecture/overview.md`, `docs/architecture/cli.md`, `docs/architecture/service.md`, `docs/architecture/conventions.md`, `README.md`
- Test: none new (full suite is the test)

**Interfaces:**
- Consumes: the finished implementation of Tasks 1–6.
- Produces: dependency list without `pygit2`/`keyring`; docs matching reality.

- [ ] **Step 1: Remove `pygit2>=1.14` and `keyring>=25.0`** from `[project] dependencies` in `pyproject.toml`, then run `uv sync` (expect no resolution errors — nothing imports them anymore).

- [ ] **Step 2: Grep for stragglers**

Run: `grep -rn "pygit2\|keyring\|repo add\|LocalRepositoryMeta\|RepositoryManager\|CredentialKeyring\|ensure_dest_not_in_source" src tests docs/architecture README.md`
Expected: only archive hits under `docs/superpowers/` (historical specs/plans stay untouched) and no hits in `src/` or `tests/`.

- [ ] **Step 3: Update docs/architecture**

- `repositories.md`: single provider (`GitTemplateRepository`), subprocess transport, `clone --branch` / `fetch` + `reset --hard @{upstream}`, marker file, cache layout, no auth section.
- `overview.md`: `git/` row (`GitClient` — clone/refresh via git CLI), `cli/commands/` row (`create`, `cache`, `trust`), data-flow example → `jforge create --template url#branch` (no CredentialKeyring leg).
- `cli.md`: replace the `repo add` / `select_repo()` example with the `cache` commands.
- `service.md`: `resolve_template_meta` row → git URL (+`#branch`) → `GitRepositoryMeta`, anything else → `InvalidTemplateSourceException`; drop the `repo add` example sentence.
- `conventions.md`: replace the keyring line with "Git authentication is delegated to the user's system git (credential helpers, ssh-agent, `.ssh/config`); never store secrets in jforge".

- [ ] **Step 4: Update README.md**

Drop the "Registering template repositories" section (`jforge repo add`) and keyring sentences; `create` examples use `--template` (`jforge create --template https://github.com/<user>/my-template.git#main ./my-service`); add a short "Cache" section (`jforge cache list`, `jforge cache clean`, `jforge cache clean <url>#<branch>`); note that the system `git` must be installed and configured.

- [ ] **Step 5: Run the full gate battery**

Run: `uv run pytest && uv run lint-imports && uv run ruff check . && uv run ruff format . && uv run basedpyright && uv run ty check && uv run pre-commit run --all-files`
Expected: all green; `pytest` counts align with the rewritten suite.

- [ ] **Step 6: Commit**

```bash
git add -A
git commit -m "chore: drop pygit2 and keyring, update docs for git-only sources"
```
