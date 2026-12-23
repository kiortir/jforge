from questionary import Choice, select

from jforge.dto.config.repository import TemplateRepositoryMeta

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
    prompt_cls: type[Prompt] = select(
        "Выберите тип репозитория",
        choices=[Choice(title=name, value=cls) for name, cls in REPOSITORY_PROMPTS],
        use_shortcuts=False,
        use_indicator=False,
        instruction="(↑↓ для выбора, Enter для подтверждения)",
    ).ask()
    if prompt_cls is None:
        raise KeyboardInterrupt()
    return prompt_cls()


def select_repo() -> TemplateRepositoryMeta:
    prompt = select_repository_prompt()
    return prompt.ask()
