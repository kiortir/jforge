from collections.abc import Sequence
from pathlib import Path
from typing import override

from pygit2 import GitError

from jforge.cli.prompts.repository.auth._abc import AuthContext
from jforge.cli.prompts.repository.auth.no_auth import NoAuthStrategy
from jforge.cli.prompts.repository.auth.pool import PoolStrategy
from jforge.cli.prompts.repository.auth.ssh_scan import SshScanStrategy
from jforge.dto.config.repository import (
    GitCredentials,
    SshCredentials,
    TokenAuthRef,
    TokenCredentials,
)
from jforge.git.client import GitClient
from jforge.git.keyring import CredentialKeyring


class FakeGitClient(GitClient):
    def __init__(
        self,
        *,
        public: bool = False,
        accepted: Sequence[GitCredentials] = (),
        branches: Sequence[str] = ("main",),
    ) -> None:
        self.public: bool = public
        self.accepted: list[GitCredentials] = list(accepted)
        self.branches: list[str] = list(branches)

    @override
    def get_branches(self, url: str, credentials: GitCredentials | None = None) -> list[str]:
        if credentials is None:
            if self.public:
                return list(self.branches)
            raise GitError("auth required")
        if credentials in self.accepted:
            return list(self.branches)
        raise GitError("bad creds")


class FakeKeyring(CredentialKeyring):
    def __init__(self, pool: dict[str, GitCredentials] | None = None) -> None:
        super().__init__()
        self.pool: dict[str, GitCredentials] = dict(pool or {})

    @override
    def list_all(self) -> dict[str, GitCredentials]:
        return dict(self.pool)


def ctx(
    url: str = "u",
    git_client: GitClient | None = None,
    keyring: CredentialKeyring | None = None,
    known: tuple[Path, ...] = (),
    scan_dirs: tuple[Path, ...] = (),
) -> AuthContext:
    return AuthContext(
        url=url,
        git_client=git_client or FakeGitClient(),
        keyring=keyring or FakeKeyring(),
        known_ssh_paths=known,
        ssh_scan_dirs=scan_dirs,
    )


class TestNoAuth:
    def test_public_returns_empty_auth(self) -> None:
        r = NoAuthStrategy().try_acquire(ctx(git_client=FakeGitClient(public=True)))
        assert r is not None and r.credentials is None and r.ref is None

    def test_private_returns_none(self) -> None:
        assert NoAuthStrategy().try_acquire(ctx()) is None


class TestPool:
    def test_reuses_working_token(self) -> None:
        creds = TokenCredentials(username="u", token="tok")
        kr = FakeKeyring({"cid": creds})
        git = FakeGitClient(accepted=(creds,))
        r = PoolStrategy().try_acquire(ctx(git_client=git, keyring=kr))
        assert r is not None
        assert isinstance(r.ref, TokenAuthRef) and r.ref.credential_id == "cid"

    def test_empty_pool_returns_none(self) -> None:
        assert PoolStrategy().try_acquire(ctx()) is None

    def test_non_working_token_skipped(self) -> None:
        creds = TokenCredentials(username="u", token="bad")
        kr = FakeKeyring({"cid": creds})
        assert PoolStrategy().try_acquire(ctx(git_client=FakeGitClient(), keyring=kr)) is None


class TestSshScan:
    def test_known_path_tried_first(self, tmp_path: Path) -> None:
        key = tmp_path / "id_rsa"
        key.touch()
        good = SshCredentials(ssh_key_path=key)
        git = FakeGitClient(accepted=(good,))
        r = SshScanStrategy().try_acquire(ctx(git_client=git, known=(key,)))
        assert r is not None
        assert isinstance(r.ref, SshCredentials)
        assert r.credentials == good

    def test_scan_dir_finds_key(self, tmp_path: Path) -> None:
        key = tmp_path / "id_ed25519"
        key.touch()
        good = SshCredentials(ssh_key_path=key)
        git = FakeGitClient(accepted=(good,))
        r = SshScanStrategy().try_acquire(ctx(git_client=git, scan_dirs=(tmp_path,)))
        assert r is not None and r.credentials == good

    def test_nothing_works_returns_none(self, tmp_path: Path) -> None:
        assert (
            SshScanStrategy().try_acquire(ctx(git_client=FakeGitClient(), scan_dirs=(tmp_path,)))
            is None
        )
