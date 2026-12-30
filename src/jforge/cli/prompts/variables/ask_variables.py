import sys
from collections.abc import Sequence

import questionary
from jinja2 import StrictUndefined
from jinja2.sandbox import ImmutableSandboxedEnvironment

from jforge.dto.template.manifest import TemplateVariable
from jforge.exceptions.prompt import (
    ComputedVariablePresetException,
    InvalidPresetValueException,
    MissingVariableValueException,
    UnknownVariableException,
)
from jforge.exceptions.template import DefaultRenderException
from jforge.template.filters import SAFE_FILTERS
from jforge.template.render_errors import RENDER_ERRORS, exc_message

_ENV = ImmutableSandboxedEnvironment(undefined=StrictUndefined, keep_trailing_newline=True)
_ENV.filters.update(SAFE_FILTERS)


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
    _check_preset_keys(specs, preset)

    values: dict[str, str | list[str]] = {}
    for spec in specs:
        if spec.computed is not None:
            continue

        if spec.name in preset:
            values[spec.name] = _value_from_preset(spec, preset[spec.name])
        elif spec.type is not None:
            continue
        else:
            values[spec.name] = _value_without_preset(spec, values)

    return values


def _check_preset_keys(
    specs: Sequence[TemplateVariable], preset: dict[str, str | list[str]]
) -> None:
    """Reject unknown preset keys and presets targeting computed variables."""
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


def _value_from_preset(spec: TemplateVariable, value: str | list[str]) -> str | list[str]:
    """Validate a --set preset value against the variable's declared kind."""
    if spec.kind == "multiselect":
        return _validate_multiselect_value(spec, value)
    # List presets are only meaningful for multiselect; other kinds take a string.
    assert isinstance(value, str), f"preset for '{spec.name}' must be str for kind={spec.kind}"
    return _validate_kind_value(spec, value)


def _value_without_preset(
    spec: TemplateVariable, values: dict[str, str | list[str]]
) -> str | list[str]:
    """Resolve a value without a preset: declared default (non-interactive) or prompt.

    A string default is rendered as a jinja template over the values resolved
    so far (see ``_render_default``); typed kinds keep literal defaults.
    """
    if not sys.stdin.isatty():
        if spec.kind == "multiselect" and spec.default is not None:
            return _validate_multiselect_value(spec, spec.default)
        if spec.default is not None:
            value = _render_default(spec, values)
            if spec.kind == "choice" and value not in (spec.options or []):
                raise InvalidPresetValueException(
                    f"Отрендеренный default переменной '{spec.name}' не входит "
                    f"в допустимые варианты: {', '.join(spec.options or [])}"
                )
            return value
        raise MissingVariableValueException(
            f"Переменная '{spec.name}' не задана: "
            f"укажите --set {spec.name}=... или default в манифесте"
        )

    answer = _ask_by_kind(spec, values)
    if answer is None:
        raise KeyboardInterrupt
    if spec.kind == "multiselect":
        return _validate_multiselect_value(spec, answer)
    # The checkbox (list answers) is handled by the multiselect branch above.
    assert isinstance(answer, str), f"answer for '{spec.name}' must be str for kind={spec.kind}"
    return _validate_kind_value(spec, answer)


def _ask_by_kind(
    spec: TemplateVariable, values: dict[str, str | list[str]]
) -> str | list[str] | None:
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
    # int/float answers are parsed afterwards by _validate_kind_value.
    # The manifest validator allows list defaults only for multiselect, so a
    # non-multiselect default is str | None here. Text-kind defaults render as
    # jinja templates; int/float defaults stay literal (they are typed values).
    if isinstance(spec.default, str) and spec.kind not in ("int", "float"):
        default = _render_default(spec, values)
    else:
        default = spec.default if isinstance(spec.default, str) else ""
    return questionary.text(message, default=default).ask()


def _render_default(spec: TemplateVariable, values: dict[str, str | list[str]]) -> str:
    """Render a declared default as a jinja template over the resolved values.

    Literal defaults pass through rendering unchanged, so plain strings keep
    working exactly as before. Typed kinds (int/float/confirm) and list
    (multiselect) defaults are not display strings: they stay literal.
    """
    default = spec.default
    if not isinstance(default, str) or spec.kind in ("int", "float", "confirm"):
        # Non-str defaults are multiselect lists (pydantic forbids list defaults
        # for other kinds) and are handled by the caller.
        return default if isinstance(default, str) else ""
    try:
        return _ENV.from_string(default).render(**values)
    except RENDER_ERRORS as exc:
        raise DefaultRenderException(
            f"Не удалось отрендерить default переменной '{spec.name}' "
            f"('{default}'): {exc_message(exc)}"
        ) from exc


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
            f"Некорректное значение --set {spec.name}=...: допустимы только 'true' или 'false'"
        )
    return value


def _validate_multiselect_value(spec: TemplateVariable, value: str | list[str]) -> list[str]:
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
