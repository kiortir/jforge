from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from jforge.dto.config.repository import SshCredentials, TokenCredentials
from jforge.git import GitClient


@pytest.fixture
def git_client():
    return GitClient()


@pytest.fixture
def sample_repo_url():
    return "https://github.com/octocat/Hello-World.git"


@pytest.fixture
def token_credentials():
    return TokenCredentials(username="user", token="tok")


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


class TestGetCallbacks:
    def test_token_credentials_return_userpass(self, token_credentials):
        from pygit2 import RemoteCallbacks, UserPass

        cb = GitClient()._get_callbacks(token_credentials)
        assert isinstance(cb, RemoteCallbacks)
        assert isinstance(cb.credentials, UserPass)
        assert cb.credentials.credential_tuple == ("user", "tok")

    def test_ssh_credentials_use_git_username(self, ssh_credentials):
        from pygit2 import Keypair

        cb = GitClient()._get_callbacks(ssh_credentials)
        assert isinstance(cb.credentials, Keypair)
        assert cb.credentials.credential_tuple[0] == "git"

    def test_none_credentials_returns_none(self):
        assert GitClient()._get_callbacks(None) is None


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
