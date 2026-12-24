"""Filters that are safe to expose to template authors.

Only functions listed in ``SAFE_FILTERS`` may ever be wired into a rendering
environment: they must not grant access to the file system or the runtime.
"""

import re
from collections.abc import Callable

from jforge.exceptions.template import TemplateRenderException

__all__ = ["SAFE_FILTERS", "regex_replace", "slugify"]


def slugify(value: str) -> str:
    """Turn an arbitrary string into a lowercase slug of ``a-z0-9`` and ``-``."""
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def regex_replace(value: str, pattern: str, replacement: str) -> str:
    """Replace occurrences of ``pattern`` in ``value`` with ``replacement``."""
    try:
        return re.sub(pattern, replacement, value)
    except re.error as exc:
        raise TemplateRenderException(
            f"Некорректное регулярное выражение '{pattern}': {exc}"
        ) from exc


SAFE_FILTERS: dict[str, Callable[..., str]] = {
    "slugify": slugify,
    "regex_replace": regex_replace,
}
