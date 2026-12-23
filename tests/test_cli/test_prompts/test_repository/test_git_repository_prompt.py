from pathlib import Path
from unittest.mock import patch

import jforge.cli.prompts.repository.git_repository_prompt as grp
from jforge.cli.prompts.repository.git_repository_prompt import GitRepositoryPrompt
from jforge.dto.config.repository import GitRepositoryMeta, SshCredentials


class FakeGitClient:
    def __init__(self):
        self.branches = ["main", "dev"]

    def get_branches(self, url, credentials=None):
        return list(self.branches)


class FakeConfig:
    def __init__(self, repos=()):
        self.repositories = list(repos)


class FakeConfigManager:
    def __init__(self, repos=()):
        self.config = FakeConfig(repos)


def _q(value):
    return type("Q", (), {"ask": lambda self: value})()


def test_known_ssh_paths_collected_from_ssh_refs():
    key = Path("/home/u/.ssh/id_rsa")
    ssh_meta = GitRepositoryMeta(
        url="git@x:y.git", auth=SshCredentials(ssh_key_path=key)
    )
    prompt = GitRepositoryPrompt(
        git_client=FakeGitClient(),
        config_manager=FakeConfigManager(repos=(ssh_meta,)),
    )
    assert prompt._known_ssh_paths() == (key,)


def test_known_ssh_paths_empty_without_ssh_refs():
    prompt = GitRepositoryPrompt(
        git_client=FakeGitClient(),
        config_manager=FakeConfigManager(repos=[]),
    )
    assert prompt._known_ssh_paths() == ()


def test_ask_returns_meta_with_public_auth():
    from jforge.cli.prompts.repository.auth import AcquiredAuth

    prompt = GitRepositoryPrompt(
        git_client=FakeGitClient(),
        config_manager=FakeConfigManager(repos=[]),
    )
    with (
        patch.object(grp, "CredentialsCollector") as Coll,
        patch.object(grp.questionary, "text", side_effect=lambda *a, **k: _q("desc")),
        patch.object(grp.questionary, "select", side_effect=lambda *a, **k: _q("main")),
    ):
        Coll.default.return_value.acquire.return_value = AcquiredAuth(None, None)
        meta = prompt.ask()
    assert meta.auth is None
    assert meta.branch == "main"
    assert meta.description == "desc"
