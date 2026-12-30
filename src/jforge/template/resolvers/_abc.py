"""Contract implemented by host-side variable resolvers.

A resolver owns one ``type`` of typed template variables (e.g. ``maven``).
Resolvers register under the ``jforge.resolvers`` entry-point group; the core
only knows this protocol and the registry, never concrete resolver packages.
"""

from abc import ABC, abstractmethod
from collections.abc import Sequence
from typing import ClassVar

from jforge.dto.template.manifest import TemplateVariable
from jforge.template.types import TemplateValues

__all__ = ["Resolver"]


class Resolver(ABC):
    """Batch resolver for typed template variables of one ``type``."""

    name: ClassVar[str]

    @abstractmethod
    def resolve(self, specs: Sequence[TemplateVariable], values: TemplateValues) -> TemplateValues:
        """Return ``values`` extended with resolved values for ``specs``.

        Specs whose ``name`` is already present in ``values`` are presets;
        the registry drops them before dispatch, so resolvers never see them.
        """
