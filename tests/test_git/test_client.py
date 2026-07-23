from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from jforge.dto.config.repository import HttpCredentials, SshCredentials
from jforge.git import GitClient


@pytest.fixture
def git_client():
    return GitClient()


@pytest.fixture
def sample_repo_url():
    return "https://github.com/octocat/Hello-World.git"


@pytest.fixture
def https_credentials():
    return HttpCredentials(username="user", password="pass")


@pytest.fixture
def ssh_credentials(tmp_path):
    key_path = tmp_path / "id_rsa"
    key_path.touch()
    return SshCredentials(ssh_key_path=key_path)


@pytest.fixture
def local_repo():
    """Create a local git repo for testing"""
    with TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        repo_path = Path(tmpdir) / "test-repo"
        
        import pygit2
        repo = pygit2.init_repository(str(repo_path))
        
        # Create initial commit
        sig = pygit2.Signature("Test", "test@test.com")
        tree = repo.TreeBuilder().write()
        repo.create_commit("HEAD", sig, sig, "Initial commit", tree, [])
        
        # Add remote
        repo.remotes.create("origin", "https://github.com/octocat/Hello-World.git")
        
        yield repo_path


@pytest.mark.network
def test_get_branches(git_client, sample_repo_url):
    branches = git_client.get_branches(sample_repo_url)
    assert isinstance(branches, list)
    assert len(branches) > 0
    assert all(isinstance(b, str) for b in branches)


@pytest.mark.network
def test_clone(git_client, sample_repo_url):
    with TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        clone_path = Path(tmpdir) / "cloned"
        git_client.clone(sample_repo_url, clone_path)
        
        assert clone_path.exists()
        assert (clone_path / ".git").exists()


def test_pull(git_client, local_repo):
    # This test verifies pull doesn't crash
    # In real scenario, we'd need a remote with changes
    git_client.pull(local_repo)


@pytest.mark.network
def test_get_branches_with_none_credentials(git_client, sample_repo_url):
    branches = git_client.get_branches(sample_repo_url, credentials=None)
    assert isinstance(branches, list)
    assert len(branches) > 0


@pytest.mark.network
def test_clone_with_none_credentials(git_client, sample_repo_url):
    with TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        clone_path = Path(tmpdir) / "cloned"
        git_client.clone(sample_repo_url, clone_path, credentials=None)

        assert clone_path.exists()
        assert (clone_path / ".git").exists()
