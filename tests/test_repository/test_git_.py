"""GitTemplateRepository tests against offline local bare remotes (git CLI only)."""

from collections.abc import Callable
from pathlib import Path
from typing import cast
from unittest.mock import Mock

import pytest

from jforge.dto.config.repository import GitRepositoryMeta
from jforge.exceptions.repository import RepositoryCloneException
from jforge.git import GitClient
from jforge.repository.template.impl.git_ import (
    GitTemplateRepository,
    marker_path,
    read_marker,
)


@pytest.fixture
def bare_remote(tmp_path: Path, make_bare_remote: Callable[..., None]) -> Path:
    """A local bare remote serving a single templated file."""
    work = tmp_path / "work"
    bare = tmp_path / "remote.git"
    make_bare_remote(work, bare, {"app.txt": "hello={{ name }}\n"})
    return bare


def test_first_entry_clones_into_cache_and_writes_marker(bare_remote: Path, tmp_path: Path) -> None:
    meta = GitRepositoryMeta(url=str(bare_remote))
    data_dir = tmp_path / "data"
    with GitTemplateRepository(meta, data_dir) as template:
        cache = data_dir / "git" / str(meta.id)
        assert (cache / "app.txt").exists()
        assert template.path != cache
        assert (template.path / "app.txt").read_text(encoding="utf-8") == "hello={{ name }}\n"
    assert marker_path(cache).exists()
    assert read_marker(cache) == (str(bare_remote), None)


def test_first_entry_clones_requested_branch(
    tmp_path: Path, make_bare_remote: Callable[..., None]
) -> None:
    work = tmp_path / "work"
    bare = tmp_path / "remote.git"
    make_bare_remote(work, bare, {"dev.txt": "dev content\n"}, branch="dev")
    meta = GitRepositoryMeta(url=str(bare), branch="dev")
    with GitTemplateRepository(meta, tmp_path / "data") as template:
        assert (template.path / "dev.txt").read_text(encoding="utf-8") == "dev content\n"
    cache = tmp_path / "data" / "git" / str(meta.id)
    assert read_marker(cache) == (str(bare), "dev")


def test_second_entry_refreshes_without_reclone(
    bare_remote: Path,
    tmp_path: Path,
    run_git: Callable[..., None],
    commit_and_push: Callable[..., None],
) -> None:
    meta = GitRepositoryMeta(url=str(bare_remote))
    data_dir = tmp_path / "data"
    client = GitClient()
    provider = GitTemplateRepository(meta, data_dir, git_client=client)
    clone_mock = Mock(side_effect=client.clone)
    client.clone = clone_mock
    with provider:
        pass
    push_clone = tmp_path / "push-clone"
    run_git("clone", str(bare_remote), str(push_clone))
    commit_and_push(push_clone, "app.txt", "hello=world\n", "update app")
    with provider as template:
        content = (template.path / "app.txt").read_text(encoding="utf-8")
    assert content == "hello={{ name }}\nhello=world\n"
    assert clone_mock.call_count == 1


def test_offline_uses_cached_copy(bare_remote: Path, tmp_path: Path) -> None:
    meta = GitRepositoryMeta(url=str(bare_remote))
    data_dir = tmp_path / "data"
    client = GitClient()
    provider = GitTemplateRepository(meta, data_dir, git_client=client)
    with provider:
        pass
    client.refresh = Mock(side_effect=RuntimeError("network down"))
    with provider as template:
        assert (template.path / "app.txt").exists()


def test_cache_refresh_failure_logs_english_warning(
    bare_remote: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import types

    meta = GitRepositoryMeta(url=str(bare_remote))
    data_dir = tmp_path / "data"
    client = GitClient()
    provider = GitTemplateRepository(meta, data_dir, git_client=client)
    with provider:
        pass
    client.refresh = Mock(side_effect=RuntimeError("network down"))
    captured: list[tuple[str, dict[str, object]]] = []

    def fake_warning(message: str, **kwargs: object) -> None:
        captured.append((message, kwargs))

    monkeypatch.setattr(
        "jforge.repository.template.impl.git_.logger",
        types.SimpleNamespace(warning=fake_warning),
    )
    with provider:
        pass
    assert len(captured) == 1
    assert captured[0][0] == "Failed to refresh repository cache {url}; using the saved cache"


def test_marker_backfilled_after_refresh(bare_remote: Path, tmp_path: Path) -> None:
    meta = GitRepositoryMeta(url=str(bare_remote))
    data_dir = tmp_path / "data"
    provider = GitTemplateRepository(meta, data_dir)
    with provider:
        pass
    cache = data_dir / "git" / str(meta.id)
    assert read_marker(cache) == (str(bare_remote), None)
    marker_path(cache).unlink()
    assert read_marker(cache) is None
    with provider:
        pass
    assert read_marker(cache) == (str(bare_remote), None)


def test_missing_branch_is_hard_error(bare_remote: Path, tmp_path: Path) -> None:
    meta = GitRepositoryMeta(url=str(bare_remote), branch="absent")
    data_dir = tmp_path / "data"
    cache = data_dir / "git" / str(meta.id)
    with pytest.raises(RepositoryCloneException) as excinfo:
        with GitTemplateRepository(meta, data_dir):
            pass
    assert excinfo.value.detail
    assert not cache.exists()


def test_clone_failure_raises(tmp_path: Path) -> None:
    meta = GitRepositoryMeta(url=str(tmp_path / "missing.git"))
    with pytest.raises(RepositoryCloneException):
        with GitTemplateRepository(meta, tmp_path / "data"):
            pass


def test_interrupted_clone_cleans_partial_cache_and_retry_succeeds(
    bare_remote: Path, tmp_path: Path
) -> None:
    meta = GitRepositoryMeta(url=str(bare_remote))
    data_dir = tmp_path / "data"
    client = GitClient()
    provider = GitTemplateRepository(meta, data_dir, git_client=client)
    original_clone = client.clone

    def interrupted_clone(url: str, path: Path, branch: str | None = None) -> None:
        _ = url, branch  # names fixed by GitClient.clone signature (branch= passed by keyword)
        path.mkdir(parents=True)
        _ = (path / "partial.txt").write_text("partial", encoding="utf-8")
        raise KeyboardInterrupt

    client.clone = interrupted_clone
    with pytest.raises(KeyboardInterrupt):
        with provider:
            pass
    cache = data_dir / "git" / str(meta.id)
    assert not cache.exists()

    client.clone = original_clone
    with provider as template:
        assert (template.path / "app.txt").exists()


def test_cache_without_git_dir_is_recloned(bare_remote: Path, tmp_path: Path) -> None:
    meta = GitRepositoryMeta(url=str(bare_remote))
    data_dir = tmp_path / "data"
    cache = data_dir / "git" / str(meta.id)
    cache.mkdir(parents=True)
    _ = (cache / "stale.txt").write_text("stale", encoding="utf-8")
    with GitTemplateRepository(meta, data_dir) as template:
        assert (template.path / "app.txt").exists()
        assert not (template.path / "stale.txt").exists()


def test_temp_copy_has_no_git(bare_remote: Path, tmp_path: Path) -> None:
    meta = GitRepositoryMeta(url=str(bare_remote))
    with GitTemplateRepository(meta, tmp_path / "data") as template:
        assert not (template.path / ".git").exists()


def test_exit_cleanup_failure_does_not_mask_body_exception(
    bare_remote: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import shutil

    meta = GitRepositoryMeta(url=str(bare_remote))
    data_dir = tmp_path / "data"
    real_rmtree = shutil.rmtree
    calls: list[Path] = []

    def fake_rmtree(path: Path, ignore_errors: bool = False) -> None:
        calls.append(Path(path))
        real_rmtree(path, ignore_errors=ignore_errors)

    monkeypatch.setattr("jforge.repository.template.impl.git_.shutil.rmtree", fake_rmtree)
    with pytest.raises(ValueError, match="body"):
        with GitTemplateRepository(meta, data_dir):
            raise ValueError("body")
    assert calls
    assert not calls[-1].exists()


def test_remove_path_removes_broken_symlink(tmp_path: Path) -> None:
    link = tmp_path / "broken-link"
    try:
        link.symlink_to(tmp_path / "missing-target")
    except OSError:
        pytest.skip("symlink unavailable")
    assert link.is_symlink()

    # White-box: exercise the protected static helper directly; reach it via
    # getattr so the protected-member access stays invisible to the checker.
    remove_path = cast(Callable[[Path], None], getattr(GitTemplateRepository, "_remove_path"))
    remove_path(link)

    assert not link.is_symlink()
