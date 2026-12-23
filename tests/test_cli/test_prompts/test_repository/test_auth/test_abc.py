import pytest

from jforge.cli.prompts.repository.auth._abc import (
    AcquiredAuth,
    AuthContext,
    AuthStrategy,
)


class TestAuthContext:
    def test_defaults(self):
        ctx = AuthContext(url="u", git_client=object(), keyring=object())
        assert ctx.url == "u"
        assert ctx.known_ssh_paths == ()
        assert ctx.ssh_scan_dirs == ()


class TestAcquiredAuth:
    def test_public_repr(self):
        a = AcquiredAuth(credentials=None, ref=None)
        assert a.credentials is None
        assert a.ref is None


class TestAuthStrategyIsAbstract:
    def test_cannot_instantiate(self):
        with pytest.raises(TypeError):
            AuthStrategy()  # type: ignore[abstract]
