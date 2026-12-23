from pathlib import Path

import questionary

from jforge.dto.config.repository import LocalRepositoryMeta

from .._abc import Prompt


class LocalRepositoryPrompt(Prompt[LocalRepositoryMeta]):

    def ask(self) -> LocalRepositoryMeta:
        answer = self.ask_input(questionary.path("Введите путь к папке-репозиторию"))
        return LocalRepositoryMeta(path=Path(answer).resolve())
