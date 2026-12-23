from pygit2 import GitError

from jforge.dto.config.repository import SshCredentials, TokenAuthRef

from ._abc import AcquiredAuth, AuthContext, AuthStrategy


class PoolStrategy(AuthStrategy):
    """Reuses a previously-stored credential that still works for this URL."""

    def try_acquire(self, ctx: AuthContext) -> AcquiredAuth | None:
        for credential_id, creds in ctx.keyring.list_all().items():
            try:
                ctx.git_client.get_branches(ctx.url, creds)
            except GitError:
                continue
            ref = (
                creds
                if isinstance(creds, SshCredentials)
                else TokenAuthRef(credential_id=credential_id)
            )
            return AcquiredAuth(credentials=creds, ref=ref)
        return None
