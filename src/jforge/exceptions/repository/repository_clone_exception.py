class RepositoryCloneException(RuntimeError):

    def __init__(self, url: str) -> None:
        self.url = url
        super().__init__(
            f"Не удалось клонировать репозиторий: {self.url}. "
            "Если он приватный — добавьте его через jforge repo add"
        )
