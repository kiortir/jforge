from pathlib import Path
from unittest.mock import MagicMock, patch

import keyring
import pytest

from jforge.dto.config.repository import (
    HttpCredentials,
    SshCredentials,
)
from jforge.git.keyring import CredentialKeyring


@pytest.fixture
def credential_keyring():
    return CredentialKeyring(service="test-service")


@pytest.fixture
def http_creds():
    return HttpCredentials(username="user", password="pass")


@pytest.fixture
def ssh_creds(tmp_path):
    return SshCredentials(ssh_key_path=tmp_path / "id_rsa")


SAMPLE_URL = "https://github.com/octocat/Hello-World.git"


class TestMakeKey:
    def test_returns_prefixed_url(self, credential_keyring):
        result = credential_keyring._make_key(SAMPLE_URL)
        assert result == f"git:{SAMPLE_URL}"


class TestStore:
    @patch.object(keyring, "set_password")
    def test_calls_set_password(self, mock_set, credential_keyring, http_creds):
        credential_keyring.store(SAMPLE_URL, http_creds)
        mock_set.assert_called_once_with(
            "test-service",
            f"git:{SAMPLE_URL}",
            http_creds.model_dump_json(),
        )

    @patch.object(keyring, "set_password")
    def test_store_ssh_credentials(self, mock_set, credential_keyring, ssh_creds):
        credential_keyring.store(SAMPLE_URL, ssh_creds)
        mock_set.assert_called_once()
        assert ssh_creds.model_dump_json() in mock_set.call_args.args


class TestRetrieve:
    @patch.object(keyring, "get_password")
    def test_retrieves_http_credentials(self, mock_get, credential_keyring, http_creds):
        mock_get.return_value = http_creds.model_dump_json()
        result = credential_keyring.retrieve(SAMPLE_URL)
        assert result is not None
        assert isinstance(result, HttpCredentials)
        assert result.username == "user"
        assert result.password == "pass"

    @patch.object(keyring, "get_password")
    def test_retrieves_ssh_credentials(self, mock_get, credential_keyring, ssh_creds):
        mock_get.return_value = ssh_creds.model_dump_json()
        result = credential_keyring.retrieve(SAMPLE_URL)
        assert result is not None
        assert isinstance(result, SshCredentials)

    @patch.object(keyring, "get_password")
    def test_returns_none_when_not_found(self, mock_get, credential_keyring):
        mock_get.return_value = None
        result = credential_keyring.retrieve(SAMPLE_URL)
        assert result is None


class TestDelete:
    @patch.object(keyring, "delete_password")
    def test_returns_true_on_success(self, mock_del, credential_keyring):
        result = credential_keyring.delete(SAMPLE_URL)
        assert result is True
        mock_del.assert_called_once_with("test-service", f"git:{SAMPLE_URL}")

    @patch.object(keyring, "delete_password")
    def test_returns_false_on_error(self, mock_del, credential_keyring):
        mock_del.side_effect = keyring.errors.PasswordDeleteError("fail")
        result = credential_keyring.delete(SAMPLE_URL)
        assert result is False


class TestHasCredentials:
    @patch.object(keyring, "get_password")
    def test_returns_true_when_exists(self, mock_get, credential_keyring, http_creds):
        mock_get.return_value = http_creds.model_dump_json()
        assert credential_keyring.has_credentials(SAMPLE_URL) is True

    @patch.object(keyring, "get_password")
    def test_returns_false_when_missing(self, mock_get, credential_keyring):
        mock_get.return_value = None
        assert credential_keyring.has_credentials(SAMPLE_URL) is False
