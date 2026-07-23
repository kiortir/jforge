from pathlib import Path

import questionary
from pygit2 import GitError

from jforge.dto.config.repository import (
    GitCredentials,
    GitRepositoryMeta,
    HttpCredentials,
    SshCredentials,
)
from jforge.git.client import GitClient
from jforge.git.keyring import CredentialKeyring

from .._abc import Prompt


class GitRepositoryPrompt(Prompt[GitRepositoryMeta]):

    def __init__(self) -> None:
        self.git_client = GitClient()
        self.keyring = CredentialKeyring()

    def ask(self) -> GitRepositoryMeta:
        url = self.ask_input(
            questionary.text("Ссылка на репозиторий", validate=self._validate_git_url)
        )
        credentials = self._ask_credentials(url)
        branches = self._get_branches(url, credentials)

        return GitRepositoryMeta(
            url=url,
            branch=branches,
            description=questionary.text("Описание").ask() or "",
            credentials=credentials,
        )

    def _validate_git_url(self, value: str) -> bool | str:
        if value.startswith(("git@", "https://")):
            return True

        return "Введите корректный git URL"

    def _ask_credentials(self, url: str) -> GitCredentials | None:
        try:
            self.git_client.get_branches(url)
            return None
        except GitError:
            pass

        stored = self.keyring.retrieve(url)
        if stored is not None:
            try:
                self.git_client.get_branches(url, stored)
                questionary.print("Используются сохранённые учётные данные", style="bold green")
                return stored
            except GitError:
                questionary.print("Сохранённые учётные данные недействительны", style="bold yellow")

        if url.startswith("https://"):
            return self._ask_https_credentials(url)
        else:
            return self._ask_ssh_credentials(url)

    def _ask_https_credentials(self, url: str) -> HttpCredentials | None:
        questionary.print("Требуется аутентификация (HTTPS)", style="bold")
        username = self.ask_input(questionary.text("Имя пользователя"))
        password = self.ask_input(questionary.password("Пароль"))
        credentials = HttpCredentials(username=username, password=password)

        try:
            self.git_client.get_branches(url, credentials)
            if questionary.confirm("Сохранить учётные данные?", default=True).ask():
                self.keyring.store(url, credentials)
            return credentials
        except GitError:
            questionary.print("Неверные учётные данные", style="bold red")
            return None

    def _ask_ssh_credentials(self, url: str) -> SshCredentials | None:
        questionary.print("Требуется аутентификация (SSH)", style="bold")
        key_path = self.ask_input(
            questionary.text("Путь к SSH ключу", validate=lambda v: True if v else "Введите путь")
        )
        credentials = SshCredentials(ssh_key_path=Path(key_path))

        try:
            self.git_client.get_branches(url, credentials)
            if questionary.confirm("Сохранить учётные данные?", default=True).ask():
                self.keyring.store(url, credentials)
            return credentials
        except GitError:
            questionary.print("Не удалось подключиться с указанным ключом", style="bold red")
            return None

    def _get_branches(self, url: str, credentials: GitCredentials | None = None):
        branch_options = self.git_client.get_branches(url, credentials)
        return self.ask_input(
            questionary.select(
                "Ветка",
                choices=branch_options,
            )
        )
