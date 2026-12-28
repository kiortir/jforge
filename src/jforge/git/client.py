import subprocess
from pathlib import Path

from jforge.exceptions.repository import RepositoryCloneException, RepositoryRefreshException

_GIT_NOT_FOUND_DETAIL = "git не найден в PATH"
_STDERR_TAIL_LIMIT = 500


def _run(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    """Run the system ``git`` CLI, capturing output; never raises on nonzero exit."""
    return subprocess.run(["git", *args], capture_output=True, text=True, cwd=cwd)


def _tail(text: str, limit: int = _STDERR_TAIL_LIMIT) -> str:
    """Return the stripped tail of ``text`` limited to ``limit`` characters."""
    return text.strip()[-limit:]


class GitClient:
    """Git transport backed by the system ``git`` CLI via subprocess."""

    def clone(self, url: str, path: Path, branch: str | None = None) -> None:
        """Clone ``url`` into ``path``, optionally checking out ``branch``."""
        args = ["clone"]
        if branch is not None:
            args += ["--branch", branch]
        args += [url, str(path)]
        try:
            proc = _run(args)
        except FileNotFoundError as exc:
            raise RepositoryCloneException(url, detail=_GIT_NOT_FOUND_DETAIL) from exc
        if proc.returncode != 0:
            raise RepositoryCloneException(url, detail=_tail(proc.stderr))

    def refresh(self, path: Path) -> None:
        """Fast-forward the cache at ``path`` to its upstream tip."""
        commands = (["fetch", "origin"], ["reset", "--hard", "@{upstream}"])
        for args in commands:
            try:
                proc = _run(args, cwd=path)
            except FileNotFoundError as exc:
                raise RepositoryRefreshException(path, detail=_GIT_NOT_FOUND_DETAIL) from exc
            if proc.returncode != 0:
                raise RepositoryRefreshException(path, detail=_tail(proc.stderr))
