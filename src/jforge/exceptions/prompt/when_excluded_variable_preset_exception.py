from jforge.exceptions.base import JForgeException


class WhenExcludedVariablePresetException(JForgeException):
    """Raised when a variable excluded by its ``when`` condition is set via --set."""
