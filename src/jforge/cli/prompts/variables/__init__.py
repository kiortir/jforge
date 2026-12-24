import sys
from collections.abc import Sequence

import questionary

from jforge.dto.template.manifest import TemplateVariable
from jforge.exceptions.prompt import (
    ComputedVariablePresetException,
    InvalidPresetValueException,
    MissingVariableValueException,
    UnknownVariableException,
)


def ask_variables(
    specs: Sequence[TemplateVariable], preset: dict[str, str | list[str]]
) -> dict[str, str | list[str]]:
    """Collect template variable values: from --set preset, from defaults, or interactively.

    Computed specs (``computed`` set) are skipped: their values are resolved later,
    so they are never asked and never required — a preset key targeting one is an error.
    Typed specs (``type`` set, e.g. maven) are resolved later too; without a preset
    they are left out of the result, a preset key is recorded as-is (pin semantics).

    Regular specs are prompted by their declared ``kind`` (text/choice/multiselect/
    confirm/int/float/password) and both preset and typed-in values are validated against it.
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

    values: dict[str, str | list[str]] = {}
    for spec in specs:
        if spec.computed is not None:
            continue

        if spec.name in preset:
            if spec.kind == "multiselect":
                values[spec.name] = _validate_multiselect_value(
                    spec, preset[spec.name]
                )
            else:
                values[spec.name] = _validate_kind_value(spec, preset[spec.name])
            continue

        if spec.type is not None:
            continue

        if not sys.stdin.isatty():
            if spec.kind == "multiselect" and spec.default is not None:
                values[spec.name] = _validate_multiselect_value(spec, spec.default)
                continue
            if spec.default is not None:
                values[spec.name] = spec.default
                continue
            raise MissingVariableValueException(
                f"Переменная '{spec.name}' не задана: "
                f"укажите --set {spec.name}=... или default в манифесте"
            )

        answer = _ask_by_kind(spec)
        if answer is None:
            raise KeyboardInterrupt
        if spec.kind == "multiselect":
            values[spec.name] = _validate_multiselect_value(spec, answer)
        else:
            values[spec.name] = _validate_kind_value(spec, answer)

    return values


def _ask_by_kind(spec: TemplateVariable) -> str | list[str] | None:
    """Ask one variable interactively via the prompt function its kind selects."""
    message = spec.prompt or spec.name
    if spec.kind == "multiselect":
        return questionary.checkbox(message, choices=spec.options or []).ask()
    if spec.kind == "choice":
        return questionary.select(message, choices=spec.options or []).ask()
    if spec.kind == "confirm":
        confirmed = questionary.confirm(message, default=spec.default == "true").ask()
        return None if confirmed is None else ("true" if confirmed else "false")
    if spec.kind == "password":
        return questionary.password(message).ask()
    # "text", "int" and "float" (and unset kind) use the plain text prompt;
    # int/float answers are parsed afterwards by _validate_kind_value
    return questionary.text(message, default=spec.default or "").ask()


def _validate_kind_value(spec: TemplateVariable, value: str) -> str:
    """Check a --set preset or typed-in value against the variable's declared kind."""
    if spec.kind == "int":
        try:
            int(value)
        except ValueError as exc:
            raise InvalidPresetValueException(
                f"Некорректное значение --set {spec.name}=...: ожидалось целое число"
            ) from exc
    elif spec.kind == "float":
        try:
            float(value)
        except ValueError as exc:
            raise InvalidPresetValueException(
                f"Некорректное значение --set {spec.name}=...: ожидалось число"
            ) from exc
    elif spec.kind == "choice":
        options = spec.options or []
        if value not in options:
            raise InvalidPresetValueException(
                f"Некорректное значение --set {spec.name}=...: "
                f"допустимые варианты: {', '.join(options)}"
            )
    elif spec.kind == "confirm" and value not in ("true", "false"):
        raise InvalidPresetValueException(
            f"Некорректное значение --set {spec.name}=...: "
            f"допустимы только 'true' или 'false'"
        )
    return value


def _validate_multiselect_value(
    spec: TemplateVariable, value: str | list[str]
) -> list[str]:
    """Check a --set preset or checkbox answer against the declared options.

    A string is split on commas with trimming; empty items are dropped, so an
    empty string yields ``[]``. A list is taken as is. Every item must be one
    of ``options``; duplicates are removed and the result follows the order of
    ``options``.
    """
    options = spec.options or []
    items = value.split(",") if isinstance(value, str) else list(value)
    cleaned = [item.strip() for item in items]
    cleaned = [item for item in cleaned if item]
    for item in cleaned:
        if item not in options:
            raise InvalidPresetValueException(
                f"Некорректное значение --set {spec.name}=...: "
                f"допустимые варианты: {', '.join(options)}"
            )
    deduped = dict.fromkeys(cleaned)
    return [option for option in options if option in deduped]
