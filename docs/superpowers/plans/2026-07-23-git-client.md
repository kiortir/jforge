# Git Client Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create a Git client class with get_branches, clone, and pull methods using pygit2.

**Architecture:** Single `GitClient` class handles all git operations. get_branches uses temporary bare repo with fetch, clone uses pygit2.clone_repository, pull fetches and checks out latest commit.

**Tech Stack:** pygit2, Python 3.14+

## Global Constraints

- Python >=3.14 (from pyproject.toml)
- pygit2 >=2.0 (new dependency)
- Config path: platform-dependent via `user_data_dir("jforge")`
- Config file: `config.json`

---

## File Structure

```
src/jforge/git/
├── __init__.py      # Re-exports GitClient
└── client.py        # GitClient class
tests/
└── test_git/
    ├── __init__.py
    └── test_client.py  # Unit tests for GitClient
```

---

### Task 1: Add pygit2 dependency

**Files:**
- Modify: `pyproject.toml:10-19`

**Interfaces:**
- Consumes: None
- Produces: None (dependency setup only)

- [ ] **Step 1: Add pygit2 to dependencies**

Edit `pyproject.toml` to add `pygit2>=2.0`:

```toml
dependencies = [
    "jinja2>=3.1.6",
    "loguru>=0.7.3",
    "platformdirs>=4.0",
    "pydantic>=2.13.4",
    "pydantic-settings>=2.14.2",
    "pygit2>=2.0",
    "pyyaml>=6.0.3",
    "questionary>=2.1.1",
    "typer>=0.27.0",
]
```

- [ ] **Step 2: Install dependency**

Run: `uv sync`

Expected: `pygit2` installed successfully

- [ ] **Step 3: Commit**

```bash
git add pyproject.toml uv.lock
git commit -m "chore: add pygit2 dependency"
```

---

### Task 2: Create GitClient class

**Files:**
- Create: `src/jforge/git/__init__.py`
- Create: `src/jforge/git/client.py`

**Interfaces:**
- Consumes: None
- Produces: `GitClient` class

- [ ] **Step 1: Create client.py with GitClient**

Create `src/jforge/git/client.py`:

```python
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

- [ ] **Step 2: Create __init__.py with re-export**

Create `src/jforge/git/__init__.py`:

```python
from jforge.git.client import GitClient

__all__ = ["GitClient"]
```

- [ ] **Step 3: Verify imports work**

Run: `uv run python -c "from jforge.git import GitClient; print('OK')"`

Expected: `OK`

- [ ] **Step 4: Commit**

```bash
git add src/jforge/git/
git commit -m "feat: add GitClient with get_branches, clone, pull methods"
```

---

### Task 3: Write unit tests

**Files:**
- Create: `tests/test_git/__init__.py`
- Create: `tests/test_git/test_client.py`

**Interfaces:**
- Consumes: `GitClient`
- Produces: Test suite

- [ ] **Step 1: Create test directory structure**

Create empty `tests/test_git/__init__.py`

- [ ] **Step 2: Write test_client.py**

Create `tests/test_git/test_client.py`:

```python
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from jforge.git import GitClient


@pytest.fixture
def git_client():
    return GitClient()


@pytest.fixture
def sample_repo_url():
    return "https://github.com/octocat/Hello-World.git"


@pytest.fixture
def local_repo():
    """Create a local git repo for testing"""
    with TemporaryDirectory() as tmpdir:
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


def test_get_branches(git_client, sample_repo_url):
    branches = git_client.get_branches(sample_repo_url)
    assert isinstance(branches, list)
    assert len(branches) > 0
    assert all(isinstance(b, str) for b in branches)


def test_clone(git_client, sample_repo_url):
    with TemporaryDirectory() as tmpdir:
        clone_path = Path(tmpdir) / "cloned"
        git_client.clone(sample_repo_url, clone_path)
        
        assert clone_path.exists()
        assert (clone_path / ".git").exists()


def test_pull(git_client, local_repo):
    # This test verifies pull doesn't crash
    # In real scenario, we'd need a remote with changes
    git_client.pull(local_repo)
```

- [ ] **Step 3: Run tests**

Run: `uv run pytest tests/test_git/test_client.py -v`

Expected: All 3 tests PASS

- [ ] **Step 4: Commit**

```bash
git add tests/test_git/
git commit -m "test: add unit tests for GitClient"
```

---

### Task 4: Integration smoke test

**Files:**
- None (manual verification)

**Interfaces:**
- Consumes: All previous tasks
- Produces: Verified working component

- [ ] **Step 1: Verify module import**

Run: `uv run python -c "from jforge.git import GitClient; client = GitClient(); print(client.get_branches('https://github.com/octocat/Hello-World.git'))"`

Expected: List of branches like `['main', 'master']`

- [ ] **Step 2: Run full test suite**

Run: `uv run pytest tests/ -v`

Expected: All tests PASS

- [ ] **Step 3: Final commit (if needed)**

```bash
git add -A
git status
```

Only commit if there are uncommitted changes.
