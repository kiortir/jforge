"""Cache-namespace helpers shared by template resolution and cache management."""

import os
import shutil
import stat
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

from jforge.repository.template.impl.git_ import read_marker


def split_url_branch(arg: str) -> tuple[str, str | None]:
    """Split a git URL with an optional ``#branch`` suffix.

    Splits on the last ``#``; a URL without ``#`` yields no branch.
    """
    parts = arg.rsplit("#", 1)
    if len(parts) == 1:
        return arg, None
    url, branch = parts
    if not branch:
        msg = f"Пустое имя ветки после '#': {arg!r}"
        raise ValueError(msg)
    return url, branch


def git_cache_id(url: str, branch: str | None = None) -> UUID:
    """Return a deterministic cache id for a git URL and optional branch."""
    identity = f"{url}#{branch}" if branch is not None else url
    return uuid5(NAMESPACE_URL, identity)


def _remove_readonly_and_retry(
    func: Callable[[str], object], path: str, exc: BaseException
) -> None:
    # Windows: read-only files (e.g. git objects) cannot be unlinked until the
    # read-only attribute is cleared; chmod and retry the removal once.
    del exc
    os.chmod(path, stat.S_IWRITE)
    _ = func(path)


def _rmtree_force(path: Path) -> None:
    """Remove a cache entry of any node type, surviving read-only files."""
    if path.is_symlink():
        path.unlink(missing_ok=True)
    elif path.is_dir():
        shutil.rmtree(path, onexc=_remove_readonly_and_retry)
    elif path.exists():
        path.unlink(missing_ok=True)


def _dir_size(path: Path) -> int:
    """Return the total size in bytes of all files under ``path``."""
    total = 0
    for item in path.rglob("*"):
        if not item.is_file():
            continue
        try:
            total += item.stat().st_size
        except OSError:
            # The file vanished mid-scan; skip it from the size sum.
            continue
    return total


def _parse_uuid(key: str) -> UUID | None:
    """Return ``key`` as a UUID, or ``None`` when it is not a UUID string."""
    try:
        return UUID(key)
    except ValueError:
        return None


@dataclass(frozen=True)
class CacheEntry:
    """One cache entry as reported by :meth:`CacheManager.list_entries`."""

    id: UUID
    url: str | None
    branch: str | None
    size_bytes: int


class CacheManager:
    """Lists and removes cache entries under the ``git`` namespace directory."""

    def __init__(self, data_dir: Path):
        self._namespace: Path = Path(data_dir) / "git"

    def list_entries(self) -> tuple[CacheEntry, ...]:
        """Report every child directory of the git namespace as an entry."""
        return tuple(self._build_entry(path) for path in self._child_dirs())

    def clean_all(self) -> int:
        """Remove the whole git namespace and return the removed entry count."""
        children = self._child_dirs()
        for path in children:
            _rmtree_force(path)
        # Unconditional: junk-only or empty namespaces must not survive either
        # (a missing namespace is a no-op).
        _rmtree_force(self._namespace)
        return len(children)

    def clean_one(self, key: str) -> int:
        """Remove the entry (or entries) the cache key addresses.

        A UUID key addresses one entry; ``url#branch`` addresses one branch
        entry; a bare URL removes the branchless entry plus every entry whose
        marker url equals the URL exactly. Unknown or corrupt keys remove
        nothing and are not an error path.
        """
        entry_id = _parse_uuid(key)
        if entry_id is not None:
            return self._clean_by_id(entry_id)
        try:
            url, branch = split_url_branch(key)
        except ValueError:
            # A malformed key (e.g. an empty '#' fragment) matches nothing.
            return 0
        if branch is not None:
            return self._clean_branch_entry(url, branch)
        return self._clean_url_cascade(url)

    def _child_dirs(self) -> list[Path]:
        if not self._namespace.is_dir():
            return []
        # Skip stray non-UUID directories so listing never crashes on junk.
        return sorted(
            path
            for path in self._namespace.iterdir()
            if path.is_dir() and _parse_uuid(path.name) is not None
        )

    def _build_entry(self, path: Path) -> CacheEntry:
        marker = read_marker(path)
        url, branch = marker if marker is not None else (None, None)
        return CacheEntry(id=UUID(path.name), url=url, branch=branch, size_bytes=_dir_size(path))

    def _clean_by_id(self, entry_id: UUID) -> int:
        path = self._namespace / str(entry_id)
        if not path.is_dir():
            return 0
        _rmtree_force(path)
        return 1

    def _clean_branch_entry(self, url: str, branch: str) -> int:
        path = self._namespace / str(git_cache_id(url, branch))
        if not path.is_dir():
            return 0
        _rmtree_force(path)
        return 1

    def _clean_url_cascade(self, url: str) -> int:
        default_id = str(git_cache_id(url))
        removed = 0
        for path in self._child_dirs():
            marker = read_marker(path)
            marker_url = marker[0] if marker is not None else None
            if path.name == default_id or marker_url == url:
                _rmtree_force(path)
                removed += 1
        return removed
