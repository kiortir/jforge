from jforge.exceptions.base import JForgeException


class InvalidTemplateConfigException(JForgeException):
    """Raised when a per-directory ``jforge.yml`` is malformed or its ``when`` fails."""
