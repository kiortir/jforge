from jforge.exceptions.base import JForgeException


class RepositoryCloneException(JForgeException):
    def __init__(self, url: str) -> None:
        self.url: str = url
        super().__init__(
            f"Не удалось клонировать репозиторий: {self.url}. "
            + "Если он приватный — добавьте его через jforge repo add"
        )
