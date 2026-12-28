from unittest.mock import MagicMock, patch

import keyring
import pytest

from jforge.dto.config.repository import TokenCredentials
from jforge.git.keyring import CredentialKeyring


@pytest.fixture
def kr() -> CredentialKeyring:
    return CredentialKeyring(service="test-service")


@pytest.fixture
def token_creds() -> TokenCredentials:
    return TokenCredentials(username="u", token="tok")


class TestStore:
    @patch.object(keyring, "set_password")
    @patch.object(keyring, "get_password", return_value=None)
    def test_store_returns_id_and_writes_blob(
        self,
        _get: MagicMock,
        mock_set: MagicMock,
        kr: CredentialKeyring,
        token_creds: TokenCredentials,
    ) -> None:
        cid = kr.store(token_creds)
        assert isinstance(cid, str) and cid
        assert mock_set.call_count == 1
        _service, _key, value = mock_set.call_args.args
        assert _key == "git-credentials"
        assert cid in value
        assert "tok" in value


class TestRetrieve:
    @patch.object(keyring, "get_password")
    def test_retrieve_returns_validated_token(
        self, mock_get: MagicMock, kr: CredentialKeyring, token_creds: TokenCredentials
    ) -> None:
        cid = "abc"
        mock_get.return_value = '{"abc": ' + token_creds.model_dump_json() + "}"
        result = kr.retrieve(cid)
        assert isinstance(result, TokenCredentials)
        assert result.token == "tok"

    @patch.object(keyring, "get_password", return_value=None)
    def test_retrieve_missing_returns_none(self, _get: MagicMock, kr: CredentialKeyring) -> None:
        assert kr.retrieve("nope") is None


class TestListAll:
    @patch.object(keyring, "get_password")
    def test_list_all_returns_dict(
        self, mock_get: MagicMock, kr: CredentialKeyring, token_creds: TokenCredentials
    ) -> None:
        mock_get.return_value = '{"a": ' + token_creds.model_dump_json() + "}"
        result = kr.list_all()
        assert set(result) == {"a"}
        assert isinstance(result["a"], TokenCredentials)


class TestDelete:
    @patch.object(keyring, "get_password")
    @patch.object(keyring, "set_password")
    def test_delete_existing_returns_true(
        self,
        _set: MagicMock,
        mock_get: MagicMock,
        kr: CredentialKeyring,
        token_creds: TokenCredentials,
    ) -> None:
        mock_get.return_value = '{"a": ' + token_creds.model_dump_json() + "}"
        assert kr.delete("a") is True

    @patch.object(keyring, "get_password", return_value=None)
    def test_delete_missing_returns_false(self, _get: MagicMock, kr: CredentialKeyring) -> None:
        assert kr.delete("a") is False
