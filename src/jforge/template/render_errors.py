"""Shared mapping of jinja2 rendering failures to domain exception messages.

Both ``renderer`` and ``computed`` render in a sandboxed environment and wrap
failures into their own domain exception; the set of catchable render errors
and the message extraction rule live here so the call sites cannot drift.
"""

from jinja2.exceptions import (
    SecurityError,
    TemplateRuntimeError,
    TemplateSyntaxError,
    UndefinedError,
)

from jforge.exceptions.template import TemplateRenderException

__all__ = ["RENDER_ERRORS", "exc_message"]

RENDER_ERRORS: tuple[type[Exception], ...] = (
    UndefinedError,
    TemplateSyntaxError,
    TemplateRuntimeError,
    SecurityError,
    TypeError,
    TemplateRenderException,
)


def exc_message(exc: Exception) -> str:
    """Extract a human-readable message from jinja2 or domain exceptions.

    Jinja2 exceptions expose ``.message``; domain exceptions fall back to ``str()``.
    """
    message = getattr(exc, "message", None)
    return str(exc) if message is None else str(message)
