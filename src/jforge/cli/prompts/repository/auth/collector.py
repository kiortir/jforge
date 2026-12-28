from ._abc import AcquiredAuth, AuthContext
from .no_auth import NoAuthStrategy
from .pool import PoolStrategy
from .ssh_scan import SshScanStrategy
from .token import TokenPromptStrategy


class CredentialsCollector:
    """Runs auth strategies in order; returns the first that succeeds."""

    def __init__(self, strategies):
        self._strategies = list(strategies)

    def acquire(self, ctx: AuthContext) -> AcquiredAuth | None:
        for strategy in self._strategies:
            result = strategy.try_acquire(ctx)
            if result is not None:
                return result
        return None

    @classmethod
    def default(cls) -> "CredentialsCollector":
        return cls(
            [
                NoAuthStrategy(),
                PoolStrategy(),
                SshScanStrategy(),
                TokenPromptStrategy(),
            ]
        )
