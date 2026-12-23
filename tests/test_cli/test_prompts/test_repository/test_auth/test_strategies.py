from jforge.cli.prompts.repository.auth._abc import AuthContext
from jforge.cli.prompts.repository.auth.no_auth import NoAuthStrategy
from jforge.cli.prompts.repository.auth.pool import PoolStrategy
from jforge.cli.prompts.repository.auth.ssh_scan import SshScanStrategy
from jforge.dto.config.repository import SshCredentials, TokenAuthRef, TokenCredentials


class FakeGitClient:
    from pygit2 import GitError

    def __init__(self, *, public=False, accepted=(), branches=("main",)):
        self.public = public
        self.accepted = list(accepted)
        self.branches = list(branches)

    def get_branches(self, url, credentials=None):
        if credentials is None:
            if self.public:
                return list(self.branches)
            raise FakeGitClient.GitError("auth required")
        if credentials in self.accepted:
            return list(self.branches)
        raise FakeGitClient.GitError("bad creds")


class FakeKeyring:
    def __init__(self, pool=None):
        self.pool = dict(pool or {})

    def list_all(self):
        return dict(self.pool)


def ctx(url="u", git_client=None, keyring=None, known=(), scan_dirs=()):
    return AuthContext(
        url=url,
        git_client=git_client or FakeGitClient(),
        keyring=keyring or FakeKeyring(),
        known_ssh_paths=known,
        ssh_scan_dirs=scan_dirs,
    )


class TestNoAuth:
    def test_public_returns_empty_auth(self):
        r = NoAuthStrategy().try_acquire(ctx(git_client=FakeGitClient(public=True)))
        assert r is not None and r.credentials is None and r.ref is None

    def test_private_returns_none(self):
        assert NoAuthStrategy().try_acquire(ctx()) is None


class TestPool:
    def test_reuses_working_token(self):
        creds = TokenCredentials(username="u", token="tok")
        kr = FakeKeyring({"cid": creds})
        git = FakeGitClient(accepted=(creds,))
        r = PoolStrategy().try_acquire(ctx(git_client=git, keyring=kr))
        assert r is not None
        assert isinstance(r.ref, TokenAuthRef) and r.ref.credential_id == "cid"

    def test_empty_pool_returns_none(self):
        assert PoolStrategy().try_acquire(ctx()) is None

    def test_non_working_token_skipped(self):
        creds = TokenCredentials(username="u", token="bad")
        kr = FakeKeyring({"cid": creds})
        assert PoolStrategy().try_acquire(
            ctx(git_client=FakeGitClient(), keyring=kr)
        ) is None


class TestSshScan:
    def test_known_path_tried_first(self, tmp_path):
        key = tmp_path / "id_rsa"
        key.touch()
        good = SshCredentials(ssh_key_path=key)
        git = FakeGitClient(accepted=(good,))
        r = SshScanStrategy().try_acquire(ctx(git_client=git, known=(key,)))
        assert r is not None
        assert isinstance(r.ref, SshCredentials)
        assert r.credentials == good

    def test_scan_dir_finds_key(self, tmp_path):
        key = tmp_path / "id_ed25519"
        key.touch()
        good = SshCredentials(ssh_key_path=key)
        git = FakeGitClient(accepted=(good,))
        r = SshScanStrategy().try_acquire(ctx(git_client=git, scan_dirs=(tmp_path,)))
        assert r is not None and r.credentials == good

    def test_nothing_works_returns_none(self, tmp_path):
        assert (
            SshScanStrategy().try_acquire(
                ctx(git_client=FakeGitClient(), scan_dirs=(tmp_path,))
            )
            is None
        )
