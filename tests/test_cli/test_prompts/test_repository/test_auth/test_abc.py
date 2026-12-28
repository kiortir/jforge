from collections.abc import Callable
from typing import cast

import pytest

from jforge.cli.prompts.repository.auth._abc import (
    AcquiredAuth,
    AuthContext,
    AuthStrategy,
)
from jforge.git.client import GitClient
from jforge.git.keyring import CredentialKeyring


class TestAuthContext:
    def test_defaults(self) -> None:
        ctx = AuthContext(url="u", git_client=GitClient(), keyring=CredentialKeyring())
        assert ctx.url == "u"
        assert ctx.known_ssh_paths == ()
        assert ctx.ssh_scan_dirs == ()


class TestAcquiredAuth:
    def test_public_repr(self) -> None:
        a = AcquiredAuth(credentials=None, ref=None)
        assert a.credentials is None
        assert a.ref is None


class TestAuthStrategyIsAbstract:
    def test_cannot_instantiate(self) -> None:
        # Casting the class to a plain callable keeps both type checkers
        # quiet (pyright abstract-instantiation, ty abstract-class-instantiation);
        # the runtime still refuses to instantiate the abstract base class.
        cls = cast(Callable[[], object], AuthStrategy)
        with pytest.raises(TypeError):
            cls()
