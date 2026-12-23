import os
import shutil
import stat
import tempfile
from pathlib import Path

from jforge.dto.config.repository import LocalRepositoryMeta
from jforge.exceptions.repository import TemplateSourceNotFoundException
from jforge.template.template import ProjectTemplate

from .._abc import TemplateRepository


def _remove_readonly_and_retry(func, path, exc):
    # Windows: read-only files (e.g. git objects copied from the source)
    # cannot be unlinked until the read-only attribute is cleared.
    os.chmod(path, stat.S_IWRITE)
    func(path)


class LocalTemplateRepository(TemplateRepository):

    def __init__(
        self,
        meta: LocalRepositoryMeta,
        app_folder_path: Path,
        cache_namespace: str = "local",
    ):
        self.meta = meta
        self.app_folder_path = app_folder_path
        self.cache_namespace = cache_namespace
        self._temp_path: Path | None = None

    @property
    def _cache_path(self) -> Path:
        return self.app_folder_path / self.cache_namespace / str(self.meta.id)

    def __enter__(self) -> ProjectTemplate:
        source_path = self.meta.path
        if not source_path.is_dir():
            raise TemplateSourceNotFoundException(source_path)
        self._refresh_cache(source_path)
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

    def _refresh_cache(self, source_path: Path) -> None:
        # Refresh-on-use: rebuild the cache as a full copy of the source.
        # The source itself is only ever read, never modified.
        cache_path = self._cache_path
        if cache_path.exists():
            shutil.rmtree(cache_path, onexc=_remove_readonly_and_retry)
        shutil.copytree(source_path, cache_path)

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._temp_path is not None:
            shutil.rmtree(self._temp_path, ignore_errors=True)
            self._temp_path = None
