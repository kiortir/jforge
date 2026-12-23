from pathlib import Path

from jforge.dto.config.repository import LocalRepositoryMeta
from jforge.template.template import ProjectTemplate

from .._abc import TemplateRepository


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

    @property
    def _cache_path(self):
        path = self.app_folder_path / self.cache_namespace / str(self.meta.id)
        if not path.exists():
            raise RuntimeError("Шаблон не обнаружен по сохранённому пути")
        return path

    def __enter__(self) -> ProjectTemplate:
        return ProjectTemplate(self._cache_path)

    def __exit__(self):
        pass
