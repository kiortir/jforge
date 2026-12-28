from jforge.exceptions.base import JForgeException


class ComputedCycleException(JForgeException):
    """Raised when computed variable expressions reference each other in a cycle."""
