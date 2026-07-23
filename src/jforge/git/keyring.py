import keyring

from jforge.dto.config.repository import (
    GitCredentials,
    GitCredentialsAdapter,
    HttpCredentials,
    SshCredentials,
)

SERVICE_NAME = "jforge"


class CredentialKeyring:
    """Stores git credentials in the system keyring."""

    def __init__(self, service: str = SERVICE_NAME) -> None:
        self._service = service

    def _make_key(self, repository_url: str) -> str:
        return f"git:{repository_url}"

    def store(self, repository_url: str, credentials: GitCredentials) -> None:
        """Store credentials for a repository URL."""
        key = self._make_key(repository_url)
        serialized = credentials.model_dump_json()
        keyring.set_password(self._service, key, serialized)

    def retrieve(self, repository_url: str) -> GitCredentials | None:
        """Retrieve credentials for a repository URL, or None if not found."""
        key = self._make_key(repository_url)
        raw = keyring.get_password(self._service, key)
        if raw is None:
            return None
        return GitCredentialsAdapter.validate_json(raw)

    def delete(self, repository_url: str) -> bool:
        """Delete credentials for a repository URL. Returns True if deleted."""
        key = self._make_key(repository_url)
        try:
            keyring.delete_password(self._service, key)
            return True
        except keyring.errors.PasswordDeleteError:
            return False

    def has_credentials(self, repository_url: str) -> bool:
        """Check if credentials exist for a repository URL."""
        return self.retrieve(repository_url) is not None
