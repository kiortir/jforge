from jforge.cli.prompts.repository.auth import (
    AcquiredAuth,
    AuthContext,
    CredentialsCollector,
    NoAuthStrategy,
    PoolStrategy,
    SshScanStrategy,
    TokenPromptStrategy,
)


class StubStrategy:
    def __init__(self, result):
        self.result = result

    def try_acquire(self, ctx):
        return self.result


def ctx():
    return AuthContext(url="u", git_client=object(), keyring=object())


class TestCollector:
    def test_returns_first_non_none(self):
        a = AcquiredAuth(credentials=None, ref=None)
        c = CredentialsCollector([StubStrategy(None), StubStrategy(a)])
        assert c.acquire(ctx()) is a

    def test_all_none_returns_none(self):
        c = CredentialsCollector([StubStrategy(None), StubStrategy(None)])
        assert c.acquire(ctx()) is None

    def test_default_order(self):
        types = [type(s) for s in CredentialsCollector.default()._strategies]
        assert types == [
            NoAuthStrategy,
            PoolStrategy,
            SshScanStrategy,
            TokenPromptStrategy,
        ]
