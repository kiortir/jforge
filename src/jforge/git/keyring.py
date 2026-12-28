import json
from typing import Any
from uuid import uuid7

import keyring

from jforge.dto.config.repository import GitCredentials, GitCredentialsAdapter

_POOL_KEY = "git-credentials"


class CredentialKeyring:
    """Shared pool of git credentials stored in the system keyring.

    Backed by a single keyring entry (key ``git-credentials``) whose value is a
    JSON mapping ``{credential_id: credentials_dump}``. Token secrets live only
    here; the repository Meta stores just the ``credential_id``.
    """

    def __init__(self, service: str = "jforge") -> None:
        self._service = service

    def store(self, credentials: GitCredentials) -> str:
        """Store credentials, returning a new credential_id."""
        pool = self._load()
        credential_id = str(uuid7())
        pool[credential_id] = credentials.model_dump(mode="json")
        self._save(pool)
        return credential_id

    def retrieve(self, credential_id: str) -> GitCredentials | None:
        pool = self._load()
        data = pool.get(credential_id)
        if data is None:
            return None
        return GitCredentialsAdapter.validate_python(data)

    def list_all(self) -> dict[str, GitCredentials]:
        return {
            cid: GitCredentialsAdapter.validate_python(data) for cid, data in self._load().items()
        }

    def delete(self, credential_id: str) -> bool:
        pool = self._load()
        if credential_id not in pool:
            return False
        del pool[credential_id]
        self._save(pool)
        return True

    def _load(self) -> dict[str, Any]:
        raw = keyring.get_password(self._service, _POOL_KEY)
        if raw is None:
            return {}
        return json.loads(raw)

    def _save(self, pool: dict[str, Any]) -> None:
        keyring.set_password(self._service, _POOL_KEY, json.dumps(pool))
