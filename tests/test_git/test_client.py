"""GitClient tests against offline local bare remotes (system git CLI only)."""

import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from jforge.exceptions.repository import RepositoryCloneException, RepositoryRefreshException
from jforge.git import GitClient


def _git_stdout(*args: str, cwd: Path | None = None) -> str:
    """Run the system git CLI and return stripped stdout."""
    proc = subprocess.run(["git", *args], capture_output=True, text=True, check=True, cwd=cwd)
    return proc.stdout.strip()


@pytest.fixture
def git_client() -> GitClient:
    return GitClient()


@pytest.fixture
def bare_remote(tmp_path: Path, make_bare_remote: Callable[..., None]) -> Path:
    """A local bare remote serving a single file."""
    work = tmp_path / "work"
    bare = tmp_path / "remote.git"
    make_bare_remote(work, bare, {"app.txt": "hello\n"})
    return bare


def test_clone_creates_repo_with_git_dir(
    git_client: GitClient, bare_remote: Path, tmp_path: Path
) -> None:
    target = tmp_path / "cache"
    git_client.clone(str(bare_remote), target)
    assert target.exists()
    assert (target / ".git").exists()


def test_clone_branch_checks_out_requested_branch(
    git_client: GitClient, tmp_path: Path, make_bare_remote: Callable[..., None]
) -> None:
    work = tmp_path / "work"
    bare = tmp_path / "remote.git"
    make_bare_remote(work, bare, {"app.txt": "dev line\n"}, branch="dev")
    target = tmp_path / "cache"
    git_client.clone(str(bare), target, branch="dev")
    assert _git_stdout("rev-parse", "--abbrev-ref", "HEAD", cwd=target) == "dev"


def test_clone_branch_with_slash_checks_out(
    git_client: GitClient, tmp_path: Path, make_bare_remote: Callable[..., None]
) -> None:
    work = tmp_path / "work"
    bare = tmp_path / "remote.git"
    make_bare_remote(work, bare, {"app.txt": "feature line\n"}, branch="feature/x")
    target = tmp_path / "cache"
    git_client.clone(str(bare), target, branch="feature/x")
    assert _git_stdout("rev-parse", "--abbrev-ref", "HEAD", cwd=target) == "feature/x"


def test_clone_missing_remote_raises_clone_exception(git_client: GitClient, tmp_path: Path) -> None:
    url = str(tmp_path / "missing.git")
    with pytest.raises(RepositoryCloneException) as excinfo:
        git_client.clone(url, tmp_path / "cache")
    assert excinfo.value.url == url
    assert excinfo.value.detail


def test_clone_git_missing_raises_with_russian_detail(
    git_client: GitClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_run(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        raise FileNotFoundError("git binary missing")

    monkeypatch.setattr("jforge.git.client.subprocess.run", fake_run)
    with pytest.raises(RepositoryCloneException) as excinfo:
        git_client.clone("https://example.invalid/repo.git", tmp_path / "cache")
    assert "git не найден в PATH" in str(excinfo.value)


def test_refresh_advances_to_new_remote_tip(
    git_client: GitClient,
    bare_remote: Path,
    tmp_path: Path,
    run_git: Callable[..., None],
    commit_and_push: Callable[..., None],
) -> None:
    cache = tmp_path / "cache"
    git_client.clone(str(bare_remote), cache)
    head_before = _git_stdout("rev-parse", "HEAD", cwd=cache)
    push_clone = tmp_path / "push-clone"
    run_git("clone", str(bare_remote), str(push_clone))
    commit_and_push(push_clone, "app.txt", "v2\n", "update app")
    git_client.refresh(cache)
    head_after = _git_stdout("rev-parse", "HEAD", cwd=cache)
    assert head_after != head_before


def test_refresh_failure_raises_refresh_exception(git_client: GitClient, tmp_path: Path) -> None:
    with pytest.raises(RepositoryRefreshException) as excinfo:
        git_client.refresh(tmp_path)
    assert excinfo.value.path == tmp_path
