from jforge.exceptions.base import JForgeException


class PluginLintException(JForgeException):
    """Raised when a plugin fails the static AST lint guardrail."""
