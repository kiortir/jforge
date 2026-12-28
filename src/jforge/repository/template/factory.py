from pathlib import Path

from jforge.dto.config.repository import GitRepositoryMeta, TemplateRepositoryMeta
from jforge.repository.template._abc import TemplateRepository
from jforge.repository.template.impl.git_ import GitTemplateRepository


def open_repository(meta: TemplateRepositoryMeta, app_data_dir: Path) -> TemplateRepository:
    if isinstance(meta, GitRepositoryMeta):
        return GitTemplateRepository(meta, app_data_dir)
    raise TypeError(f"Неизвестный тип репозитория: {type(meta).__name__}")
