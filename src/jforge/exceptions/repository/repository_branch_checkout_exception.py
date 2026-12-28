from jforge.exceptions.base import JForgeException


class RepositoryBranchCheckoutException(JForgeException):
    def __init__(self, branch: str, url: str) -> None:
        self.branch: str = branch
        self.url: str = url
        super().__init__(
            f"Не удалось переключиться на ветку '{self.branch}' репозитория: {self.url}"
        )
