from pathlib import Path

from jforge.dto.config.repository import SshCredentials, TokenAuthRef, TokenCredentials
from jforge.git.resolve import resolve_credentials


class FakeKeyring:
    def __init__(self, mapping=None):
        self.mapping = dict(mapping or {})

    def retrieve(self, credential_id):
        return self.mapping.get(credential_id)


class TestResolve:
    def test_none_auth_returns_none(self):
        assert resolve_credentials(None, FakeKeyring()) is None

    def test_ssh_ref_returns_ssh_credentials(self):
        ref = SshCredentials(ssh_key_path=Path("/k"))
        out = resolve_credentials(ref, FakeKeyring())
        assert isinstance(out, SshCredentials)
        assert out.ssh_key_path == Path("/k")

    def test_token_ref_looks_up_keyring(self):
        creds = TokenCredentials(username="u", token="tok")
        kr = FakeKeyring({"cid": creds})
        out = resolve_credentials(TokenAuthRef(credential_id="cid"), kr)
        assert out == creds

    def test_token_ref_missing_returns_none(self):
        assert resolve_credentials(TokenAuthRef(credential_id="x"), FakeKeyring()) is None
