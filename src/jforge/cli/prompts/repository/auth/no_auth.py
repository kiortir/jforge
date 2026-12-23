from pygit2 import GitError

from ._abc import AcquiredAuth, AuthContext, AuthStrategy


class NoAuthStrategy(AuthStrategy):
    """Succeeds when the repository is publicly accessible."""

    def try_acquire(self, ctx: AuthContext) -> AcquiredAuth | None:
        try:
            ctx.git_client.get_branches(ctx.url, None)
        except GitError:
            return None
        return AcquiredAuth(credentials=None, ref=None)
