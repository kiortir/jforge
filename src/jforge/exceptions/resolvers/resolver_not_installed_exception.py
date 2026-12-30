from jforge.exceptions.base import JForgeException


class ResolverNotInstalledException(JForgeException):
    """Raised when no resolver is registered for a variable's type."""
