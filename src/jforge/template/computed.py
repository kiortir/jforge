"""Resolution of computed template variables.

Computed variables are jinja2 expressions declared in the manifest. They may
reference plain variable values and each other, so expressions are rendered in
a topological order of their references. Every expression is rendered exactly
once in an ``ImmutableSandboxedEnvironment`` with ``SAFE_FILTERS`` registered.
"""

import re
from collections.abc import Sequence

from jinja2 import StrictUndefined
from jinja2.sandbox import ImmutableSandboxedEnvironment

from jforge.dto.template.manifest import TemplateVariable
from jforge.exceptions.template import ComputedCycleException, ComputedRenderException
from jforge.template.filters import SAFE_FILTERS
from jforge.template.render_errors import RENDER_ERRORS, exc_message
from jforge.template.types import TemplateValues

__all__ = ["resolve_computed"]

_REFERENCE_PATTERN = re.compile(r"\{\{-?\s*([A-Za-z_][A-Za-z0-9_]*)")

_ENV = ImmutableSandboxedEnvironment(undefined=StrictUndefined, keep_trailing_newline=True)
_ENV.filters.update(SAFE_FILTERS)


def resolve_computed(specs: Sequence[TemplateVariable], values: TemplateValues) -> TemplateValues:
    """Resolve computed variables and return ``values`` extended with them.

    Computed expressions are rendered in topological order of their mutual
    references, so a computed variable may reference other computed variables.

    :raises ComputedCycleException: if computed expressions form a reference cycle.
    :raises ComputedRenderException: if an expression is undefined or fails to render.
    """
    computed = {spec.name: (spec, spec.computed) for spec in specs if spec.computed is not None}
    dependencies = {
        name: _extract_references(expression) & computed.keys()
        for name, (_, expression) in computed.items()
    }

    resolved = dict(values)
    for name in _topological_order(dependencies):
        spec, expression = computed[name]
        resolved[name] = _render_expression(spec, expression, resolved)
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
            cycle = visiting[visiting.index(name) :] + [name]
            raise ComputedCycleException(
                "Циклическая зависимость между вычисляемыми переменными: " + " -> ".join(cycle)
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


def _render_expression(spec: TemplateVariable, expression: str, values: TemplateValues) -> str:
    try:
        return _ENV.from_string(expression).render(**values)
    except RENDER_ERRORS as exc:
        raise ComputedRenderException(
            f"Ошибка вычисления '{spec.name}': {exc_message(exc)}"
        ) from exc
