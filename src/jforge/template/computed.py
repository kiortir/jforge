"""Resolution of computed template variables.

Computed variables are jinja2 expressions declared in the manifest. They may
reference plain variable values and each other, so expressions are rendered in
a topological order of their references. Every expression is rendered exactly
once in an ``ImmutableSandboxedEnvironment`` with ``SAFE_FILTERS`` registered.
"""

import re
from collections.abc import Sequence

from jinja2 import StrictUndefined
from jinja2.exceptions import SecurityError, TemplateSyntaxError, UndefinedError
from jinja2.sandbox import ImmutableSandboxedEnvironment

from jforge.dto.template.manifest import TemplateVariable
from jforge.exceptions.template import ComputedCycleException, ComputedRenderException, TemplateRenderException
from jforge.template.filters import SAFE_FILTERS

__all__ = ["resolve_computed"]

_REFERENCE_PATTERN = re.compile(r"\{\{-?\s*([A-Za-z_][A-Za-z0-9_]*)")

_ENV = ImmutableSandboxedEnvironment(undefined=StrictUndefined, keep_trailing_newline=True)
_ENV.filters.update(SAFE_FILTERS)


def resolve_computed(
    specs: Sequence[TemplateVariable], values: dict[str, str]
) -> dict[str, str]:
    """Resolve computed variables and return ``values`` extended with them.

    Computed expressions are rendered in topological order of their mutual
    references, so a computed variable may reference other computed variables.

    :raises ComputedCycleException: if computed expressions form a reference cycle.
    :raises ComputedRenderException: if an expression is undefined or fails to render.
    """
    computed_specs = {spec.name: spec for spec in specs if spec.computed is not None}
    dependencies = {
        name: _extract_references(spec.computed) & computed_specs.keys()
        for name, spec in computed_specs.items()
    }

    resolved = dict(values)
    for name in _topological_order(dependencies):
        resolved[name] = _render_expression(computed_specs[name], resolved)
    return resolved


def _extract_references(expression: str) -> set[str]:
    """Extract variable names referenced by ``{{ name ... }}`` expressions."""
    return set(_REFERENCE_PATTERN.findall(expression))


def _topological_order(dependencies: dict[str, set[str]]) -> list[str]:
    """Order computed variable names so references come before dependents.

    Raises ``ComputedCycleException`` listing the cycle when references are cyclic.
    """
    order: list[str] = []
    visited: set[str] = set()
    visiting: list[str] = []

    def visit(name: str) -> None:
        if name in visited:
            return
        if name in visiting:
            cycle = visiting[visiting.index(name):] + [name]
            raise ComputedCycleException(
                "Циклическая зависимость между вычисляемыми переменными: "
                + " -> ".join(cycle)
            )
        visiting.append(name)
        for reference in sorted(dependencies[name]):
            visit(reference)
        visiting.pop()
        visited.add(name)
        order.append(name)

    for name in dependencies:
        visit(name)
    return order


def _exc_message(exc: Exception) -> str:
    """Extract a human-readable message from jinja2 or domain exceptions.

    Jinja2 exceptions expose ``.message``; domain exceptions fall back to ``str()``.
    """
    message = getattr(exc, "message", None)
    return str(exc) if message is None else str(message)


def _render_expression(spec: TemplateVariable, values: dict[str, str]) -> str:
    try:
        return _ENV.from_string(spec.computed).render(**values)
    except (UndefinedError, TemplateSyntaxError, SecurityError, TemplateRenderException) as exc:
        raise ComputedRenderException(
            f"Ошибка вычисления '{spec.name}': {_exc_message(exc)}"
        ) from exc
