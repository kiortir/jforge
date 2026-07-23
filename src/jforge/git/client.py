from pathlib import Path
from tempfile import TemporaryDirectory

import pygit2


class GitClient:
    def get_branches(self, url: str) -> list[str]:
        """Get list of branches from remote repository"""
        with TemporaryDirectory() as tmpdir:
            repo = pygit2.init_repository(tmpdir, bare=True)
            remote = repo.remotes.create("origin", url)
            remote.fetch()
            branches = [
                ref.remote_name 
                for ref in repo.references.values()
                if ref.remote_name 
                and not ref.remote_name.startswith("HEAD")
            ]
            return branches

    def clone(self, url: str, path: Path) -> None:
        """Clone repository to specified path"""
        pygit2.clone_repository(url, str(path))

    def pull(self, path: Path) -> None:
        """Pull changes from remote repository"""
        repo = pygit2.Repository(str(path))
        remote = repo.remotes["origin"]
        remote.fetch()
        
        branch = repo.head.shorthand
        remote_ref = f"refs/remotes/origin/{branch}"
        remote_commit = repo.revparse_single(remote_ref)
        
        repo.checkout_tree(remote_commit)
        repo.head.set_target(remote_commit.id)
