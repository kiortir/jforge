from pathlib import Path
from tempfile import TemporaryDirectory

import pygit2
from pygit2 import RemoteCallbacks, UserPass

from jforge.dto.config.repository import (
    GitCredentials,
    HttpCredentials,
    SshCredentials,
)


class GitClient:
    def get_branches(self, url: str, credentials: GitCredentials | None = None) -> list[str]:
        """Get list of branches from remote repository"""
        with TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            repo = pygit2.init_repository(tmpdir, bare=True)
            remote = repo.remotes.create("origin", url)
            callbacks = self._get_callbacks(credentials)
            remote.fetch(callbacks=callbacks)
            branches = [
                ref.shorthand.split("/", 1)[-1]
                for ref in repo.references.iterator()
                    if ref.shorthand
                    and not ref.shorthand.startswith("HEAD")
            ]
            return branches

    def clone(self, url: str, path: Path, credentials: GitCredentials | None = None) -> None:
        """Clone repository to specified path"""
        callbacks = self._get_callbacks(credentials)
        pygit2.clone_repository(url, str(path), callbacks=callbacks)

    def pull(self, path: Path, credentials: GitCredentials | None = None) -> None:
        """Pull changes from remote repository"""
        repo = pygit2.Repository(str(path))
        remote = repo.remotes["origin"]
        callbacks = self._get_callbacks(credentials)
        remote.fetch(callbacks=callbacks)
        
        branch = repo.head.shorthand
        remote_ref = f"refs/remotes/origin/{branch}"
        remote_commit = repo.revparse_single(remote_ref)
        
        repo.checkout_tree(remote_commit)
        repo.head.set_target(remote_commit.id)

    def _get_callbacks(self, credentials: GitCredentials | None) -> RemoteCallbacks | None:
        """Create pygit2 callbacks for authentication."""
        if credentials is None:
            return None

        if isinstance(credentials, HttpCredentials):
            return RemoteCallbacks(credentials=UserPass(credentials.username, credentials.password))

        if isinstance(credentials, SshCredentials):
            credentials_file = str(credentials.ssh_key_path)
            ssh_key = pygit2.Keypair(
                credentials_file,
                f"{credentials_file}.pub",
                credentials_file,
                "",
            )
            return RemoteCallbacks(credentials=ssh_key)

        return None
