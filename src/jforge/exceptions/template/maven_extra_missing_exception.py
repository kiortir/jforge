from jforge.exceptions.base import JForgeException


class MavenExtraMissingException(JForgeException):
    """Raised when the maven extra (httpx package) is not installed."""
