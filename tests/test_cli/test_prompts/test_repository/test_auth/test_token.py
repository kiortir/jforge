from collections.abc import Sequence
from typing import override
from unittest.mock import patch

from pygit2 import GitError

from jforge.cli.prompts.repository.auth import token as token_module
from jforge.cli.prompts.repository.auth._abc import AuthContext
from jforge.cli.prompts.repository.auth.token import TokenPromptStrategy
from jforge.dto.config.repository import GitCredentials, TokenAuthRef, TokenCredentials
from jforge.git.client import GitClient
from jforge.git.keyring import CredentialKeyring


class FakeGitClient(GitClient):
    def __init__(self, accepted: Sequence[GitCredentials] = ()) -> None:
        self.accepted: list[GitCredentials] = list(accepted)

    @override
    def get_branches(self, url: str, credentials: GitCredentials | None = None) -> list[str]:
        if credentials in self.accepted:
            return ["main"]
        raise GitError("nope")


class FakeKeyring(CredentialKeyring):
    def __init__(self) -> None:
        super().__init__()
        self.stored: dict[str, GitCredentials] = {}

    @override
    def store(self, credentials: GitCredentials) -> str:
        cid = "generated-id"
        self.stored[cid] = credentials
        return cid


def make_ctx(git_client: GitClient) -> AuthContext:
    return AuthContext(url="u", git_client=git_client, keyring=FakeKeyring())


class TestTokenPrompt:
    def test_success_stores_and_returns_ref(self) -> None:
        good = TokenCredentials(username="u", token="tok")
        git = FakeGitClient(accepted=(good,))
        ctx = make_ctx(git)
        with (
            patch.object(token_module, "questionary"),
            patch.object(token_module, "_ask_text", return_value="u"),
            patch.object(token_module, "_ask_password", return_value="tok"),
        ):
            r = TokenPromptStrategy().try_acquire(ctx)
        assert r is not None
        assert isinstance(r.ref, TokenAuthRef)
        assert r.ref.credential_id == "generated-id"
        assert r.credentials == good
        assert isinstance(ctx.keyring, FakeKeyring)
        assert ctx.keyring.stored["generated-id"] == good

    def test_bad_token_then_cancel_returns_none(self) -> None:
        git = FakeGitClient(accepted=())  # nothing works
        with (
            patch.object(token_module, "questionary"),
            patch.object(token_module, "_ask_text", return_value="u"),
            patch.object(token_module, "_ask_password", return_value="bad"),
            patch.object(token_module, "_confirm", return_value=False),
        ):
            r = TokenPromptStrategy().try_acquire(make_ctx(git))
        assert r is None
