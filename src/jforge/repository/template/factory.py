from pathlib import Path

from jforge.dto.config.repository import (
    GitRepositoryMeta,
    LocalRepositoryMeta,
    RepositoryMeta,
)
from jforge.repository.template._abc import TemplateRepository
from jforge.repository.template.impl.git_ import GitTemplateRepository
from jforge.repository.template.impl.local import LocalTemplateRepository


def open_repository(meta: RepositoryMeta, app_data_dir: Path) -> TemplateRepository:
    if isinstance(meta, GitRepositoryMeta):
        return GitTemplateRepository(meta, app_data_dir)
    if isinstance(meta, LocalRepositoryMeta):
        return LocalTemplateRepository(meta, app_data_dir)
    raise TypeError(f"Неизвестный тип репозитория: {type(meta).__name__}")
