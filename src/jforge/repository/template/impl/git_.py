import json
import shutil
import tempfile
from pathlib import Path
from types import TracebackType
from typing import TypeIs, cast, override

from jforge.dto.config.repository import GitRepositoryMeta
from jforge.exceptions.repository import RepositoryCloneException
from jforge.git import GitClient
from jforge.logger import logger
from jforge.template.template import ProjectTemplate

from .._abc import TemplateRepository


def _is_str_keyed_map(value: object) -> TypeIs[dict[str, object]]:
    """Return whether ``value`` is a JSON object with string keys."""
    if not isinstance(value, dict):
        return False
    entries = cast("dict[object, object]", value)
    return all(isinstance(key, str) for key in entries)


def marker_path(cache_path: Path) -> Path:
    """Return the cache marker file path for a repository cache entry."""
    return cache_path / ".git" / "jforge" / "meta.json"


def write_marker(cache_path: Path, url: str, branch: str | None) -> None:
    """Write the cache marker linking a cache entry to its origin."""
    path = marker_path(cache_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"url": url, "branch": branch}
    _ = path.write_text(json.dumps(payload), encoding="utf-8")


def read_marker(cache_path: Path) -> tuple[str, str | None] | None:
    """Read ``(url, branch)`` from the cache marker.

    Returns ``None`` when the marker is missing or unparseable.
    """
    try:
        raw = marker_path(cache_path).read_text(encoding="utf-8")
        payload = cast("object", json.loads(raw))
    except OSError:
        return None
    except ValueError:
        return None
    if not _is_str_keyed_map(payload):
        return None
    url = payload.get("url")
    branch = payload.get("branch")
    if not isinstance(url, str):
        return None
    if branch is not None and not isinstance(branch, str):
        return None
    return url, branch


class GitTemplateRepository(TemplateRepository):
    def __init__(
        self,
        meta: GitRepositoryMeta,
        app_folder_path: Path,
        cache_namespace: str = "git",
        git_client: GitClient | None = None,
    ):
        self.meta: GitRepositoryMeta = meta
        self.app_folder_path: Path = app_folder_path
        self.cache_namespace: str = cache_namespace
        self._git_client: GitClient = git_client if git_client is not None else GitClient()
        self._temp_path: Path | None = None

    @property
    def _cache_path(self) -> Path:
        return self.app_folder_path / self.cache_namespace / str(self.meta.id)

    @override
    def __enter__(self) -> ProjectTemplate:
        self._refresh_cache()
        self._temp_path = Path(tempfile.mkdtemp())
        try:
            _ = shutil.copytree(
                self._cache_path,
                self._temp_path,
                dirs_exist_ok=True,
                ignore=shutil.ignore_patterns(".git"),
            )
        except BaseException:
            # Never leak the temp dir if the copy fails.
            shutil.rmtree(self._temp_path, ignore_errors=True)
            self._temp_path = None
            raise
        return ProjectTemplate(self._temp_path)

    def _refresh_cache(self) -> None:
        cache_path = self._cache_path
        if (cache_path / ".git").is_dir():
            # Refresh-on-use: update the cache from the remote. On failure the
            # saved cache remains valid and is used as is.
            try:
                self._git_client.refresh(cache_path)
            except Exception:
                logger.warning(
                    "Failed to refresh repository cache {url}; using the saved cache",
                    url=self.meta.url,
                )
                return
            # Legacy backfill: caches cloned before cache markers existed get
            # their marker written on the first successful refresh.
            if read_marker(cache_path) is None:
                write_marker(cache_path, self.meta.url, self.meta.branch)
            return

        if cache_path.exists():
            # A directory without .git is not a usable cache (e.g. a partial
            # clone left behind): remove it and clone fresh.
            self._remove_path(cache_path)
        try:
            self._git_client.clone(self.meta.url, cache_path, branch=self.meta.branch)
            write_marker(cache_path, self.meta.url, self.meta.branch)
        except BaseException as exc:
            # Drop the partial directory a failed or interrupted clone may have
            # left behind, so the next run sees no cache and re-clones.
            self._remove_path(cache_path)
            if isinstance(exc, Exception) and not isinstance(exc, RepositoryCloneException):
                raise RepositoryCloneException(self.meta.url) from exc
            raise

    @staticmethod
    def _remove_path(path: Path) -> None:
        if path.is_symlink():
            path.unlink(missing_ok=True)
        elif path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
        elif path.exists():
            path.unlink(missing_ok=True)

    @override
    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if self._temp_path is not None:
            shutil.rmtree(self._temp_path, ignore_errors=True)
            self._temp_path = None
