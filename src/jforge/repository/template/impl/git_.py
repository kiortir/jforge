import shutil
import tempfile
from pathlib import Path

import pygit2
from pygit2.enums import BranchType

from jforge.dto.config.repository import GitCredentials, GitRepositoryMeta
from jforge.exceptions.repository import (
    RepositoryBranchCheckoutException,
    RepositoryCloneException,
)
from jforge.git import CredentialKeyring, GitClient
from jforge.git.resolve import resolve_credentials
from jforge.logger import logger
from jforge.template.template import ProjectTemplate

from .._abc import TemplateRepository


class GitTemplateRepository(TemplateRepository):
    def __init__(
        self,
        meta: GitRepositoryMeta,
        app_folder_path: Path,
        cache_namespace: str = "git",
        git_client: GitClient | None = None,
    ):
        self.meta = meta
        self.app_folder_path = app_folder_path
        self.cache_namespace = cache_namespace
        self._git_client = git_client if git_client is not None else GitClient()
        self._temp_path: Path | None = None

    @property
    def _cache_path(self) -> Path:
        return self.app_folder_path / self.cache_namespace / str(self.meta.id)

    def __enter__(self) -> ProjectTemplate:
        credentials = resolve_credentials(self.meta.auth, CredentialKeyring())
        self._refresh_cache(credentials)
        if self.meta.branch is not None:
            self._checkout_branch(self._cache_path, self.meta.branch)
        self._temp_path = Path(tempfile.mkdtemp())
        try:
            shutil.copytree(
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

    def _refresh_cache(self, credentials: GitCredentials | None) -> None:
        cache_path = self._cache_path
        if (cache_path / ".git").is_dir():
            # Refresh-on-use: update the cache from the remote. On failure the
            # saved cache remains valid and is used as is.
            try:
                self._git_client.pull(cache_path, credentials)
            except Exception:
                logger.warning(
                    "Failed to refresh repository cache {url}; using the saved cache",
                    url=self.meta.url,
                )
            return

        if cache_path.exists():
            # A directory without .git is not a usable cache (e.g. a partial
            # clone left behind): remove it and clone fresh.
            self._remove_path(cache_path)
        try:
            self._git_client.clone(self.meta.url, cache_path, credentials)
        except BaseException as exc:
            # Drop the partial directory a failed or interrupted clone may have
            # left behind, so the next run sees no cache and re-clones.
            self._remove_path(cache_path)
            if isinstance(exc, Exception):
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

    def _checkout_branch(self, cache_path: Path, branch: str) -> None:
        try:
            repo = pygit2.Repository(str(cache_path))
            remote_branch = repo.lookup_branch(f"origin/{branch}", BranchType.REMOTE)
            if remote_branch is None:
                # The branch is absent in the remote: stay on the current head.
                logger.warning(
                    "Remote branch '{branch}' not found in {url}; staying on current HEAD",
                    branch=branch,
                    url=self.meta.url,
                )
                return
            local_branch = repo.lookup_branch(branch, BranchType.LOCAL)
            commit = remote_branch.peel(pygit2.Commit)
            if local_branch is None:
                local_branch = repo.branches.local.create(branch, commit)
            else:
                local_branch.set_target(commit.id)
            repo.checkout(local_branch)
        except (pygit2.GitError, ValueError) as exc:
            raise RepositoryBranchCheckoutException(branch, self.meta.url) from exc

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._temp_path is not None:
            shutil.rmtree(self._temp_path, ignore_errors=True)
            self._temp_path = None
