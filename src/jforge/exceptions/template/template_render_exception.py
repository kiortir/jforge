from jforge.exceptions.base import JForgeException


class TemplateRenderException(JForgeException):
    """Raised when a template cannot be rendered safely or written to the destination."""
