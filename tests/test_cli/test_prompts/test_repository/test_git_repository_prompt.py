from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, cast, override
from unittest.mock import patch

import jforge.cli.prompts.repository.git_repository_prompt as grp
from jforge.cli.prompts.repository.auth import AcquiredAuth
from jforge.cli.prompts.repository.git_repository_prompt import GitRepositoryPrompt
from jforge.config.local_config import LocalConfigManager
from jforge.dto.config import LocalConfig
from jforge.dto.config.repository import (
    GitCredentials,
    GitRepositoryMeta,
    RepositoryMeta,
    SshCredentials,
)
from jforge.git.client import GitClient


class FakeGitClient(GitClient):
    def __init__(self) -> None:
        self.branches: list[str] = ["main", "dev"]

    @override
    def get_branches(self, url: str, credentials: GitCredentials | None = None) -> list[str]:
        return list(self.branches)


class FakeConfigManager(LocalConfigManager):
    def __init__(self, repos: Sequence[RepositoryMeta] = ()) -> None:
        super().__init__()
        self._config = LocalConfig(repositories=list(repos))


class _FakeQuestion:
    """Minimal questionary stand-in returning a fixed answer."""

    def __init__(self, answer: str | None) -> None:
        self._answer: str | None = answer

    def ask(self) -> str | None:
        return self._answer


def _q(value: str | None) -> _FakeQuestion:
    return _FakeQuestion(value)


def _known_ssh_paths(prompt: GitRepositoryPrompt) -> tuple[Path, ...]:
    # getattr avoids reportPrivateUsage on the underscore method in tests.
    return cast(Callable[[], tuple[Path, ...]], getattr(prompt, "_known_ssh_paths"))()


def test_known_ssh_paths_collected_from_ssh_refs() -> None:
    key = Path("/home/u/.ssh/id_rsa")
    ssh_meta = GitRepositoryMeta(url="git@x:y.git", auth=SshCredentials(ssh_key_path=key))
    prompt = GitRepositoryPrompt(
        git_client=FakeGitClient(),
        config_manager=FakeConfigManager(repos=(ssh_meta,)),
    )
    assert _known_ssh_paths(prompt) == (key,)


def test_known_ssh_paths_empty_without_ssh_refs() -> None:
    prompt = GitRepositoryPrompt(
        git_client=FakeGitClient(),
        config_manager=FakeConfigManager(repos=[]),
    )
    assert _known_ssh_paths(prompt) == ()


def test_ask_returns_meta_with_public_auth() -> None:
    prompt = GitRepositoryPrompt(
        git_client=FakeGitClient(),
        config_manager=FakeConfigManager(repos=[]),
    )

    def fake_text(*args: Any, **kwargs: Any) -> _FakeQuestion:
        return _q("desc")

    def fake_select(*args: Any, **kwargs: Any) -> _FakeQuestion:
        return _q("main")

    with (
        patch.object(grp, "CredentialsCollector") as Coll,
        patch.object(grp.questionary, "text", side_effect=fake_text),
        patch.object(grp.questionary, "select", side_effect=fake_select),
    ):
        Coll.default.return_value.acquire.return_value = AcquiredAuth(None, None)
        meta = prompt.ask()
    assert meta.auth is None
    assert meta.branch == "main"
    assert meta.description == "desc"
