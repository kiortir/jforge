from pathlib import Path

import questionary

from jforge.cli.dependencies import build_config_manager
from jforge.cli.prompts.repository.auth import AuthContext, CredentialsCollector
from jforge.config.local_config import LocalConfigManager
from jforge.dto.config.repository import GitRepositoryMeta, SshCredentials
from jforge.git.client import GitClient
from jforge.git.keyring import CredentialKeyring

from .._abc import Prompt


class GitRepositoryPrompt(Prompt[GitRepositoryMeta]):
    def __init__(
        self,
        git_client: GitClient | None = None,
        keyring: CredentialKeyring | None = None,
        config_manager: LocalConfigManager | None = None,
    ) -> None:
        self.git_client = git_client or GitClient()
        self.keyring = keyring or CredentialKeyring()
        self.config_manager = config_manager or build_config_manager()

    def ask(self) -> GitRepositoryMeta:
        url = self.ask_input(
            questionary.text("Ссылка на репозиторий", validate=self._validate_git_url)
        )

        ctx = AuthContext(
            url=url,
            git_client=self.git_client,
            keyring=self.keyring,
            known_ssh_paths=self._known_ssh_paths(),
            ssh_scan_dirs=(Path.home() / ".ssh",),
        )
        acquired = CredentialsCollector.default().acquire(ctx)
        if acquired is None:
            raise KeyboardInterrupt

        branches = self.git_client.get_branches(url, acquired.credentials)
        branch = self.ask_input(questionary.select("Ветка", choices=branches))

        return GitRepositoryMeta(
            url=url,
            branch=branch,
            description=questionary.text("Описание").ask() or "",
            auth=acquired.ref,
        )

    def _known_ssh_paths(self) -> tuple[Path, ...]:
        return tuple(
            meta.auth.ssh_key_path
            for meta in self.config_manager.config.repositories
            if isinstance(meta, GitRepositoryMeta) and isinstance(meta.auth, SshCredentials)
        )

    def _validate_git_url(self, value: str) -> bool | str:
        if value.startswith(("git@", "https://", "ssh://")):
            return True
        return "Введите корректный git URL"
