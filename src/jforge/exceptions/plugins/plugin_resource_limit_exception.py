from jforge.exceptions.plugins.plugin_execution_exception import PluginExecutionException


class PluginResourceLimitException(PluginExecutionException):
    """Raised when a plugin exceeds a runtime resource quota."""
