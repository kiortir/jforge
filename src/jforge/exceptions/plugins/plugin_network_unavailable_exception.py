from jforge.exceptions.base import JForgeException


class PluginNetworkUnavailableException(JForgeException):
    """Raised when a plugin requires network access while the network is unavailable."""
