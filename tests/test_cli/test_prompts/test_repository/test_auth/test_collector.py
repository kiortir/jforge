from jforge.cli.prompts.repository.auth import (
    AcquiredAuth,
    AuthContext,
    AuthStrategy,
    CredentialsCollector,
    NoAuthStrategy,
    PoolStrategy,
    SshScanStrategy,
    TokenPromptStrategy,
)
from jforge.git.client import GitClient
from jforge.git.keyring import CredentialKeyring


class StubStrategy:
    def __init__(self, result: AcquiredAuth | None) -> None:
        self.result: AcquiredAuth | None = result

    def try_acquire(self, ctx: AuthContext) -> AcquiredAuth | None:
        return self.result


def ctx() -> AuthContext:
    return AuthContext(url="u", git_client=GitClient(), keyring=CredentialKeyring())


class TestCollector:
    def test_returns_first_non_none(self) -> None:
        a = AcquiredAuth(credentials=None, ref=None)
        c = CredentialsCollector([StubStrategy(None), StubStrategy(a)])
        assert c.acquire(ctx()) is a

    def test_all_none_returns_none(self) -> None:
        c = CredentialsCollector([StubStrategy(None), StubStrategy(None)])
        assert c.acquire(ctx()) is None

    def test_default_order(self) -> None:
        strategies: list[AuthStrategy] = getattr(CredentialsCollector.default(), "_strategies")
        types = [type(s) for s in strategies]
        assert types == [
            NoAuthStrategy,
            PoolStrategy,
            SshScanStrategy,
            TokenPromptStrategy,
        ]
