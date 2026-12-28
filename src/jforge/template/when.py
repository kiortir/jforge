"""Evaluation of ``when`` conditions that gate typed variables.

A ``when`` field holds a bare jinja2 expression (no ``{{ }}``). It is
evaluated against the collected values right before maven resolution:
a falsy result excludes the variable from resolution entirely, so no
network request is made for it.
"""

from collections.abc import Sequence

from jinja2 import StrictUndefined
from jinja2.sandbox import ImmutableSandboxedEnvironment

from jforge.dto.template.manifest import TemplateVariable
from jforge.exceptions.prompt import WhenExcludedVariablePresetException
from jforge.exceptions.template import WhenEvaluationException
from jforge.template.render_errors import RENDER_ERRORS, exc_message
from jforge.template.types import TemplateValues

__all__ = ["filter_when"]

_ENV = ImmutableSandboxedEnvironment(undefined=StrictUndefined)


def filter_when(
    specs: Sequence[TemplateVariable], values: TemplateValues
) -> list[TemplateVariable]:
    """Keep only specs whose ``when`` is missing or truthy.

    :raises WhenEvaluationException: if a ``when`` expression fails to
        evaluate (e.g. it references an unknown name).
    :raises WhenExcludedVariablePresetException: if an excluded variable is
        present in ``values`` (a pin through --set).
    """
    active: list[TemplateVariable] = []
    for spec in specs:
        when = spec.when
        if when is None or _evaluate(spec, when, values):
            active.append(spec)
        elif spec.name in values:
            raise WhenExcludedVariablePresetException(
                f"Переменная '{spec.name}' исключена условием when ({spec.when}) "
                "и не задаётся через --set"
            )
    return active


def _evaluate(spec: TemplateVariable, expression: str, values: TemplateValues) -> bool:
    try:
        return bool(_ENV.compile_expression(expression)(**values))
    except RENDER_ERRORS as exc:
        raise WhenEvaluationException(
            f"Ошибка вычисления условия when переменной '{spec.name}' ({expression}): "
            f"{exc_message(exc)}"
        ) from exc
