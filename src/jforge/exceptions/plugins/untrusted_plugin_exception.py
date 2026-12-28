from jforge.exceptions.base import JForgeException


class UntrustedPluginException(JForgeException):
    """Raised when a plugin originates from an untrusted source."""
