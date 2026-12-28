"""Shared git-CLI fixtures: offline bare local remotes for template-source tests.

All git access goes through the system ``git`` CLI (subprocess) against local
paths only — no network, no pygit2.
"""

import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest


@pytest.fixture
def run_git() -> Callable[..., None]:
    """Return a runner executing the system ``git`` CLI with ``check=True``."""

    def _run(*args: str, cwd: Path | None = None) -> None:
        _ = subprocess.run(["git", *args], capture_output=True, text=True, check=True, cwd=cwd)

    return _run


@pytest.fixture
def make_bare_remote(run_git: Callable[..., None]) -> Callable[..., None]:
    """Return a factory seeding ``work`` with ``files`` (rel path -> content) and cloning ``bare``."""

    def _make(work: Path, bare: Path, files: dict[str, str], branch: str = "main") -> None:
        run_git("init", "-b", branch, str(work))
        for rel, content in files.items():
            path = work / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            _ = path.write_text(content, encoding="utf-8")
        run_git("add", ".", cwd=work)
        run_git(
            "-c",
            "user.name=tester",
            "-c",
            "user.email=tester@example.com",
            "commit",
            "-m",
            "init",
            cwd=work,
        )
        run_git("clone", "--bare", str(work), str(bare))

    return _make


@pytest.fixture
def commit_and_push(run_git: Callable[..., None]) -> Callable[..., None]:
    """Return an appender for a clone of a bare remote: append, commit, push."""

    def _push(clone_dir: Path, rel: str, content: str, message: str) -> None:
        target = clone_dir / rel
        with target.open("a", encoding="utf-8") as stream:
            _ = stream.write(content)
        run_git("add", rel, cwd=clone_dir)
        run_git(
            "-c",
            "user.name=tester",
            "-c",
            "user.email=tester@example.com",
            "commit",
            "-m",
            message,
            cwd=clone_dir,
        )
        run_git("push", cwd=clone_dir)

    return _push
