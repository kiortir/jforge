from jforge.exceptions.base import JForgeException


class RepositoryCloneException(JForgeException):
    def __init__(self, url: str, detail: str | None = None) -> None:
        self.url: str = url
        self.detail: str | None = detail
        message = f"Не удалось клонировать репозиторий: {self.url}"
        if detail:
            message += f"\n{detail}"
        super().__init__(message)
