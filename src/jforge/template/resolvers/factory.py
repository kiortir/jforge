"""Registry and dispatch for typed template variable resolvers.

Resolvers register under the ``jforge.resolvers`` entry-point group, one per
variable ``type``. The ``maven`` resolver currently ships inside jforge via
its own entry point until it is extracted into a standalone package.
"""

import importlib.metadata as metadata
from collections.abc import Iterable, Sequence

from jforge.dto.template.manifest import TemplateVariable
from jforge.exceptions.resolvers import ResolverNotInstalledException
from jforge.template.resolvers._abc import Resolver
from jforge.template.types import TemplateValues

__all__ = ["resolve_typed"]

_ENTRY_POINT_GROUP = "jforge.resolvers"


def resolve_typed(
    specs: Sequence[TemplateVariable],
    values: TemplateValues,
    eps: Iterable[metadata.EntryPoint] | None = None,
) -> TemplateValues:
    """Resolve typed variables through registered resolvers.

    Pending specs (``type`` set, ``name`` not preset in ``values``) are
    grouped by ``type``; each group is dispatched in first-seen type order
    to the resolver registered for that type. Specs without ``type`` and
    presets pass through untouched, and resolvers are looked up lazily —
    a pinned-only run performs no registry access at all.

    :raises ResolverNotInstalledException: if no entry point in the
        ``jforge.resolvers`` group matches a pending spec's ``type``.
    """
    pending_by_type: dict[str, list[TemplateVariable]] = {}
    for spec in specs:
        if spec.type is not None and spec.name not in values:
            pending_by_type.setdefault(spec.type, []).append(spec)
    for type_name, type_specs in pending_by_type.items():
        resolver = _load_resolver(type_name, eps)
        values = resolver.resolve(type_specs, values)
    return values


def _load_resolver(type_name: str, eps: Iterable[metadata.EntryPoint] | None) -> Resolver:
    """Look up the resolver registered for ``type_name``.

    :raises ResolverNotInstalledException: if the group has no matching
        entry point.
    """
    discovered = metadata.entry_points(group=_ENTRY_POINT_GROUP) if eps is None else eps
    for ep in discovered:
        if ep.name == type_name:
            loaded = ep.load()
            return loaded() if isinstance(loaded, type) else loaded
    raise ResolverNotInstalledException(
        f"Не установлен резолвер для type={type_name}. "
        f"Установите пакет: uv tool install jforge --with jforge-resolver-{type_name}"
    )
