import sys
from collections.abc import Sequence

import questionary

from jforge.dto.template.manifest import TemplateVariable
from jforge.exceptions.prompt import (
    ComputedVariablePresetException,
    MissingVariableValueException,
    UnknownVariableException,
)


def ask_variables(
    specs: Sequence[TemplateVariable], preset: dict[str, str]
) -> dict[str, str]:
    """Collect template variable values: from --set preset, from defaults, or interactively.

    Computed specs (``computed`` set) are skipped: their values are resolved later,
    so they are never asked and never required — a preset key targeting one is an error.
    Typed specs (``type`` set, e.g. maven) are resolved later too; without a preset
    they are left out of the result, a preset key is recorded as-is (pin semantics).
    """
    declared_names = [spec.name for spec in specs]
    for key in preset:
        if key not in declared_names:
            raise UnknownVariableException(
                f"Неизвестная переменная '{key}'. Объявлены: {', '.join(declared_names)}"
            )

    for spec in specs:
        if spec.computed is not None and spec.name in preset:
            raise ComputedVariablePresetException(
                f"Переменная '{spec.name}' вычисляется автоматически и не задаётся через --set"
            )

    values: dict[str, str] = {}
    for spec in specs:
        if spec.computed is not None:
            continue

        if spec.name in preset:
            values[spec.name] = preset[spec.name]
            continue

        if spec.type is not None:
            continue

        if not sys.stdin.isatty():
            if spec.default is not None:
                values[spec.name] = spec.default
                continue
            raise MissingVariableValueException(
                f"Переменная '{spec.name}' не задана: "
                f"укажите --set {spec.name}=... или default в манифесте"
            )

        answer = questionary.text(
            spec.prompt or spec.name, default=spec.default or ""
        ).ask()
        if answer is None:
            raise KeyboardInterrupt
        values[spec.name] = answer

    return values
