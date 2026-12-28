from jforge.exceptions.base import JForgeException


class MavenResolutionException(JForgeException):
    """Raised when a maven variable version cannot be resolved."""
