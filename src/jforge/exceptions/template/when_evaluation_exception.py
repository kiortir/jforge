from jforge.exceptions.base import JForgeException


class WhenEvaluationException(JForgeException):
    """Raised when a ``when`` expression of a typed variable fails to evaluate."""
