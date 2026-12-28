from typing import Any
from uuid import UUID

from jforge.config.local_config import LocalConfigManager
from jforge.dto.config.repository import RepositoryMeta
from jforge.exceptions.repository import (
    RepositoryAlreadyExistsException,
    RepositoryNotFoundException,
)


class RepositoryManager:
    def __init__(self, config_manager: LocalConfigManager):
        self.config_manager = config_manager

    def add(self, repo: RepositoryMeta) -> None:
        if self.exists(repo.identity):
            raise RepositoryAlreadyExistsException(...)
        self._repositories.append(repo)
        self._save()

    def remove(self, repo_id: UUID):
        for idx, repo in enumerate(self._repositories):
            if repo.id == repo_id:
                del self._repositories[idx]
                self._save()
                return

        raise RepositoryNotFoundException(repo_id)

    def get_list(self) -> tuple[RepositoryMeta, ...]:
        return tuple(self.config_manager.config.repositories)

    def get(self, repo_id: UUID) -> RepositoryMeta:
        for repo in self._repositories:
            if repo.id == repo_id:
                return repo

        raise RepositoryNotFoundException(repo_id)

    def exists(self, identity: tuple[Any, ...]) -> bool:
        return any(repo.identity == identity for repo in self._repositories)

    def _save(self) -> None:
        self.config_manager.save(self.config_manager.config)

    @property
    def _repositories(self) -> list[RepositoryMeta]:
        return self.config_manager.config.repositories
