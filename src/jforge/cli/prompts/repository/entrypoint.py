from collections.abc import Sequence

import questionary
from questionary import Choice, select

from jforge.dto.config.repository import (
    GitRepositoryMeta,
    LocalRepositoryMeta,
    RepositoryMeta,
    TemplateRepositoryMeta,
)

from .._abc import Prompt
from .git_repository_prompt import GitRepositoryPrompt
from .local_repository_prompt import LocalRepositoryPrompt

REPOSITORY_PROMPTS: list[tuple[str, type[Prompt[TemplateRepositoryMeta]]]] = [
    (
        "Репозиторий git",
        GitRepositoryPrompt,
    ),
    (
        "Локальная папка",
        LocalRepositoryPrompt,
    ),
]


def select_repository_prompt() -> Prompt[TemplateRepositoryMeta]:
    prompt_cls: type[Prompt[TemplateRepositoryMeta]] = select(
        "Выберите тип репозитория",
        choices=[Choice(title=name, value=cls) for name, cls in REPOSITORY_PROMPTS],
        use_shortcuts=False,
        use_indicator=False,
        instruction="(↑↓ для выбора, Enter для подтверждения)",
    ).ask()
    if prompt_cls is None:
        raise KeyboardInterrupt()
    return prompt_cls()


def select_repo() -> RepositoryMeta:
    prompt = select_repository_prompt()
    meta = prompt.ask()
    # Registered prompts produce only concrete metas storable in the config.
    assert isinstance(meta, (GitRepositoryMeta, LocalRepositoryMeta))
    return meta


def _repository_title(meta: RepositoryMeta) -> str:
    if meta.description:
        return meta.description
    if isinstance(meta, GitRepositoryMeta):
        return meta.url
    if isinstance(meta, LocalRepositoryMeta):
        return str(meta.path)
    raise TypeError(f"Неизвестный тип репозитория: {type(meta).__name__}")


def select_registered_repository(metas: Sequence[RepositoryMeta]) -> RepositoryMeta:
    meta = questionary.select(
        "Выберите репозиторий шаблона",
        choices=[Choice(title=_repository_title(meta), value=meta) for meta in metas],
    ).ask()
    if meta is None:
        raise KeyboardInterrupt()
    return meta
