class RepositoryBranchCheckoutException(RuntimeError):

    def __init__(self, branch: str, url: str) -> None:
        self.branch = branch
        self.url = url
        super().__init__(
            f"Не удалось переключиться на ветку '{self.branch}' репозитория: {self.url}"
        )
