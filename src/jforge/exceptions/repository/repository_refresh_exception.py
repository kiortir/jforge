from pathlib import Path

from jforge.exceptions.base import JForgeException


class RepositoryRefreshException(JForgeException):
    def __init__(self, path: Path, detail: str | None = None) -> None:
        self.path: Path = path
        self.detail: str | None = detail
        message = f"Не удалось обновить кэш репозитория: {self.path}"
        if detail:
            message += f"\n{detail}"
        super().__init__(message)
