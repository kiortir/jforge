from pathlib import Path
from unittest.mock import Mock

import pygit2
import pytest

from jforge.dto.config.repository import GitRepositoryMeta
from jforge.exceptions.repository import (
    RepositoryBranchCheckoutException,
    RepositoryCloneException,
)
from jforge.repository.template.impl.git_ import GitTemplateRepository


def commit_file(work, repo, rel: str, content: str) -> None:
    target = work / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    repo.index.add_all()
    repo.index.write()
    signature = pygit2.Signature("tester", "tester@example.com")
    parents = [] if repo.head_is_unborn else [repo.head.target]
    repo.create_commit("HEAD", signature, signature, f"add {rel}", repo.index.write_tree(), parents)


@pytest.fixture
def remote(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    repo = pygit2.init_repository(str(work))
    commit_file(work, repo, "app.txt", "hello={{ name }}\n")
    bare = tmp_path / "remote.git"
    pygit2.clone_repository(str(work), str(bare), bare=True)
    return work, repo, bare


def test_first_entry_clones_into_cache(remote, tmp_path):
    work, repo, bare = remote
    meta = GitRepositoryMeta(url=str(bare))
    data_dir = tmp_path / "data"
    with GitTemplateRepository(meta, data_dir) as template:
        cache = data_dir / "git" / str(meta.id)
        assert (cache / "app.txt").exists()
        assert template.path != cache
        assert (template.path / "app.txt").read_text(encoding="utf-8") == "hello={{ name }}\n"


def test_second_entry_pulls_without_reclone(remote, tmp_path):
    work, repo, bare = remote
    meta = GitRepositoryMeta(url=str(bare))
    data_dir = tmp_path / "data"
    provider = GitTemplateRepository(meta, data_dir)
    client = provider._git_client
    client.clone = Mock(side_effect=client.clone)
    with provider:
        pass
    commit_file(work, repo, "app.txt", "hello=world\n")
    repo.remotes.create("origin", str(bare))
    repo.remotes["origin"].push([f"refs/heads/{repo.head.shorthand}"])
    with provider as template:
        assert (template.path / "app.txt").read_text(encoding="utf-8") == "hello=world\n"
    assert client.clone.call_count == 1


def test_offline_uses_cached_copy(remote, tmp_path):
    work, repo, bare = remote
    meta = GitRepositoryMeta(url=str(bare))
    data_dir = tmp_path / "data"
    provider = GitTemplateRepository(meta, data_dir)
    provider._git_client.pull = Mock(side_effect=RuntimeError("network down"))
    with provider:
        pass
    with provider as template:
        assert (template.path / "app.txt").exists()


def test_cache_refresh_failure_logs_english_warning(remote, tmp_path, monkeypatch):
    import types

    work, repo, bare = remote
    meta = GitRepositoryMeta(url=str(bare))
    data_dir = tmp_path / "data"
    provider = GitTemplateRepository(meta, data_dir)
    provider._git_client.pull = Mock(side_effect=RuntimeError("network down"))
    with provider:
        pass
    captured = []

    def fake_warning(message, *args, **kwargs):
        captured.append((message, args, kwargs))

    monkeypatch.setattr(
        "jforge.repository.template.impl.git_.logger",
        types.SimpleNamespace(warning=fake_warning),
    )
    with provider:
        pass
    assert len(captured) == 1
    assert captured[0][0] == (
        "Failed to refresh repository cache {url}; using the saved cache"
    )


def test_temp_copy_has_no_git(remote, tmp_path):
    work, repo, bare = remote
    meta = GitRepositoryMeta(url=str(bare))
    with GitTemplateRepository(meta, tmp_path / "data") as template:
        assert not (template.path / ".git").exists()


def test_branch_checkout(remote, tmp_path):
    work, repo, bare = remote
    repo.branches.local.create("dev", repo.head.peel())
    repo.set_head("refs/heads/dev")
    commit_file(work, repo, "dev.txt", "dev content\n")
    repo.remotes.create("origin", str(bare))
    repo.remotes["origin"].push([f"refs/heads/{repo.head.shorthand}", "refs/heads/dev"])
    meta = GitRepositoryMeta(url=str(bare), branch="dev")
    with GitTemplateRepository(meta, tmp_path / "data") as template:
        assert (template.path / "dev.txt").exists()


def test_clone_failure_raises(tmp_path):
    meta = GitRepositoryMeta(url=str(tmp_path / "missing.git"))
    with pytest.raises(RepositoryCloneException):
        with GitTemplateRepository(meta, tmp_path / "data"):
            pass


def test_interrupted_clone_cleans_partial_cache_and_retry_succeeds(remote, tmp_path):
    work, repo, bare = remote
    meta = GitRepositoryMeta(url=str(bare))
    data_dir = tmp_path / "data"
    provider = GitTemplateRepository(meta, data_dir)
    client = provider._git_client
    original_clone = client.clone

    def interrupted_clone(url, path, credentials=None):
        cache = Path(path)
        cache.mkdir(parents=True)
        (cache / "partial.txt").write_text("partial", encoding="utf-8")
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


def test_cache_without_git_dir_is_recloned(remote, tmp_path):
    work, repo, bare = remote
    meta = GitRepositoryMeta(url=str(bare))
    data_dir = tmp_path / "data"
    cache = data_dir / "git" / str(meta.id)
    cache.mkdir(parents=True)
    (cache / "stale.txt").write_text("stale", encoding="utf-8")
    with GitTemplateRepository(meta, data_dir) as template:
        assert (template.path / "app.txt").exists()
        assert not (template.path / "stale.txt").exists()


def test_branch_checkout_failure_wrapped(remote, tmp_path, monkeypatch):
    import types

    work, repo, bare = remote
    meta = GitRepositoryMeta(url=str(bare), branch="dev")
    provider = GitTemplateRepository(meta, tmp_path / "data")

    def broken_repository(*args, **kwargs):
        raise pygit2.GitError("boom")

    fake_pygit2 = types.SimpleNamespace(
        Repository=broken_repository,
        GitError=pygit2.GitError,
        GIT_BRANCH_REMOTE=pygit2.GIT_BRANCH_REMOTE,
    )
    monkeypatch.setattr("jforge.repository.template.impl.git_.pygit2", fake_pygit2)
    with pytest.raises(RepositoryBranchCheckoutException) as excinfo:
        with provider:
            pass
    message = str(excinfo.value)
    assert "dev" in message
    assert str(bare) in message


def test_exit_cleanup_failure_does_not_mask_body_exception(remote, tmp_path, monkeypatch):
    import shutil

    work, repo, bare = remote
    meta = GitRepositoryMeta(url=str(bare))
    data_dir = tmp_path / "data"
    real_rmtree = shutil.rmtree
    calls = []

    def fake_rmtree(path, ignore_errors=False):
        calls.append(Path(path))
        if not ignore_errors:
            raise PermissionError("read-only")
        real_rmtree(path, ignore_errors=True)

    monkeypatch.setattr(
        "jforge.repository.template.impl.git_.shutil.rmtree", fake_rmtree
    )
    with pytest.raises(ValueError, match="body"):
        with GitTemplateRepository(meta, data_dir):
            raise ValueError("body")
    assert calls
    assert not calls[-1].exists()


def test_remove_path_removes_broken_symlink(tmp_path):
    link = tmp_path / "broken-link"
    try:
        link.symlink_to(tmp_path / "missing-target")
    except OSError:
        pytest.skip("symlink unavailable")
    assert link.is_symlink()

    GitTemplateRepository._remove_path(link)

    assert not link.is_symlink()


def test_missing_remote_branch_warns_and_stays_on_head(remote, tmp_path, monkeypatch):
    import types

    work, repo, bare = remote
    meta = GitRepositoryMeta(url=str(bare), branch="absent")
    captured = []

    def fake_warning(message, *args, **kwargs):
        captured.append((message, args, kwargs))

    monkeypatch.setattr(
        "jforge.repository.template.impl.git_.logger",
        types.SimpleNamespace(warning=fake_warning),
    )
    with GitTemplateRepository(meta, tmp_path / "data") as template:
        assert (template.path / "app.txt").exists()
    assert len(captured) == 1
    assert "absent" in str(captured[0])


def test_existing_branch_moves_to_new_remote_tip(remote, tmp_path):
    work, repo, bare = remote
    repo.branches.local.create("dev", repo.head.peel())
    repo.set_head("refs/heads/dev")
    commit_file(work, repo, "dev.txt", "dev content\n")
    repo.remotes.create("origin", str(bare))
    repo.remotes["origin"].push([f"refs/heads/{repo.head.shorthand}", "refs/heads/dev"])
    meta = GitRepositoryMeta(url=str(bare), branch="dev")
    data_dir = tmp_path / "data"
    provider = GitTemplateRepository(meta, data_dir)
    with provider as template:
        assert (template.path / "dev.txt").read_text(encoding="utf-8") == "dev content\n"
    commit_file(work, repo, "dev2.txt", "dev v2\n")
    repo.remotes["origin"].push([f"refs/heads/{repo.head.shorthand}"])
    with provider as template:
        assert (template.path / "dev2.txt").read_text(encoding="utf-8") == "dev v2\n"
    cache = data_dir / "git" / str(meta.id)
    cache_repo = pygit2.Repository(str(cache))
    assert cache_repo.head.shorthand == "dev"
    assert cache_repo.branches.local["dev"].target == cache_repo.branches.remote["origin/dev"].target
