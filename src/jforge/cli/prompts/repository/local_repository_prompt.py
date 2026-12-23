import questionary

from jforge.dto.config.repository import LocalRepositoryMeta

from .._abc import Prompt


class LocalRepositoryPrompt(Prompt[LocalRepositoryMeta]):

    def ask(self) -> LocalRepositoryMeta:
        return LocalRepositoryMeta(
            path=questionary.path("Введите путь к папке-репозиторию").ask()
        )
