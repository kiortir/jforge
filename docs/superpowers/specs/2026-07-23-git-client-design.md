# Design: Git Client

## Goal

Create a Git client class that can:
- Get list of branches from a remote repository
- Clone a repository to a specified path
- Pull changes from a remote repository

## Library

Use `pygit2` (already in project dependencies).

## Class `GitClient`

```python
# src/jforge/git/client.py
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
```

## File Structure

```
src/jforge/git/
├── __init__.py      # Re-exports GitClient
└── client.py        # GitClient class
```

## Dependencies

Add to `pyproject.toml`:
```toml
dependencies = [
    ...
    "pygit2>=2.0",
]
```

## Behavior

- **get_branches:** Creates temporary bare repo, fetches, reads refs, returns branch names
- **clone:** Clones to specified path using `pygit2.clone_repository`
- **pull:** Fetches and checks out latest commit on current branch

## Integration

This component will be used later by `GitTemplateRepository` to work with git-based template repositories.
