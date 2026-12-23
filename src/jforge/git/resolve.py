from jforge.dto.config.repository import (
    GitAuthRef,
    GitCredentials,
    SshCredentials,
    TokenAuthRef,
)


def resolve_credentials(auth, keyring) -> GitCredentials | None:
    """Map a stored auth reference back to runtime credentials.

    SSH refs are their own credentials (the path is not secret); token refs are
    resolved through the keyring credential pool.
    """
    if auth is None:
        return None
    if isinstance(auth, SshCredentials):
        return auth
    if isinstance(auth, TokenAuthRef):
        return keyring.retrieve(auth.credential_id)
    return None
