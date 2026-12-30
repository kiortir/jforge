import importlib
import re
from collections.abc import Callable
from typing import NoReturn, cast

import pytest
import questionary

from jforge.cli.prompts.variables import ask_variables
from jforge.dto.template.manifest import TemplateVariable
from jforge.exceptions.prompt import (
    ComputedVariablePresetException,
    InvalidPresetValueException,
    MissingVariableValueException,
    UnknownVariableException,
)
from jforge.exceptions.template import DefaultRenderException

# The package re-exports the ask_variables function, shadowing the submodule,
# so the module itself cannot be reached as an attribute and is fetched from
# sys.modules by name. The validator is module-private (reportPrivateUsage
# forbids importing it directly), so it is fetched by name too and the cast
# restores its real signature for the direct call sites below.
_ask_variables_module = importlib.import_module("jforge.cli.prompts.variables.ask_variables")
_validate_multiselect_value = cast(
    "Callable[[TemplateVariable, str | list[str]], list[str]]",
    getattr(_ask_variables_module, "_validate_multiselect_value"),
)


class FakeStdin:
    def __init__(self, tty: bool) -> None:
        self._tty = tty

    def isatty(self) -> bool:
        return self._tty


def _never_ask(message: str) -> Callable[..., NoReturn]:
    """Build a prompt stub that fails the test when the prompt is reached."""

    def _fail(*args: object, **kwargs: object) -> NoReturn:
        pytest.fail(message)

    return _fail


def test_preset_skips_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(questionary, "text", _never_ask("prompt должен быть пропущен"))
    assert ask_variables([TemplateVariable(name="a")], {"a": "1"}) == {"a": "1"}


def test_unknown_preset_key_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(False))
    with pytest.raises(UnknownVariableException):
        ask_variables([TemplateVariable(name="a")], {"b": "1"})


def test_nontty_uses_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(False))
    assert ask_variables([TemplateVariable(name="a", default="x")], {}) == {"a": "x"}


def test_nontty_missing_default_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(False))
    with pytest.raises(MissingVariableValueException):
        ask_variables([TemplateVariable(name="a")], {})


def test_interactive_prompt_uses_prompt_and_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(True))
    captured: dict[str, object] = {}

    def fake_text(message: str, **kwargs: object) -> object:
        captured.update(message=message, **kwargs)

        class _Question:
            def ask(self) -> str:
                return "typed"

        return _Question()

    monkeypatch.setattr(questionary, "text", fake_text)
    values = ask_variables([TemplateVariable(name="svc", prompt="Название", default="d")], {})
    assert values == {"svc": "typed"}
    assert captured["message"] == "Название"
    assert captured["default"] == "d"


def test_cancelled_prompt_raises_keyboard_interrupt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(True))

    def fake_text(message: str, **kwargs: object) -> object:
        class _Question:
            def ask(self) -> None:
                return None

        return _Question()

    monkeypatch.setattr(questionary, "text", fake_text)
    with pytest.raises(KeyboardInterrupt):
        ask_variables([TemplateVariable(name="a")], {})


def test_computed_skipped_without_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(False))
    monkeypatch.setattr(questionary, "text", _never_ask("prompt должен быть пропущен"))
    specs = [
        TemplateVariable(name="group_id", default="a.b"),
        TemplateVariable(
            name="package_path",
            computed="{{ group_id | replace('.', '/') | lower }}",
        ),
    ]
    assert ask_variables(specs, {}) == {"group_id": "a.b"}


def test_preset_on_computed_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(False))
    specs = [
        TemplateVariable(name="group_id"),
        TemplateVariable(
            name="package_path",
            computed="{{ group_id | replace('.', '/') | lower }}",
        ),
    ]
    with pytest.raises(ComputedVariablePresetException):
        ask_variables(specs, {"package_path": "manual"})


def test_maven_skipped_without_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(False))
    monkeypatch.setattr(questionary, "text", _never_ask("prompt должен быть пропущен"))
    specs = [
        TemplateVariable(
            name="artifact",
            type="maven",
            artifact="com.example:app",
            repo="central",
            channel="release",
        ),
        TemplateVariable(name="regular", default="x"),
    ]
    assert ask_variables(specs, {}) == {"regular": "x"}


def test_maven_preset_recorded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(False))
    specs = [
        TemplateVariable(
            name="artifact",
            type="maven",
            artifact="com.example:app",
            repo="central",
        ),
    ]
    assert ask_variables(specs, {"artifact": "com.example:pinned"}) == {
        "artifact": "com.example:pinned"
    }


def test_choice_prompt_selects_option(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(True))
    captured: dict[str, object] = {}

    def fake_select(message: str, **kwargs: object) -> object:
        captured.update(message=message, **kwargs)

        class _Question:
            def ask(self) -> str:
                return "b"

        return _Question()

    monkeypatch.setattr(questionary, "select", fake_select)
    values = ask_variables(
        [TemplateVariable(name="env", kind="choice", options=["a", "b"], prompt="Окружение")],
        {},
    )
    assert values == {"env": "b"}
    assert captured["message"] == "Окружение"
    assert captured["choices"] == ["a", "b"]


def test_confirm_stores_true_false(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(True))
    answers = iter([True, False])
    captured: dict[str, dict[str, object]] = {}

    def fake_confirm(message: str, **kwargs: object) -> object:
        captured[message] = kwargs

        class _Question:
            def ask(self) -> bool:
                return next(answers)

        return _Question()

    monkeypatch.setattr(questionary, "confirm", fake_confirm)
    values = ask_variables(
        [
            TemplateVariable(name="cache", kind="confirm", default="true"),
            TemplateVariable(name="verbose", kind="confirm"),
        ],
        {},
    )
    assert values == {"cache": "true", "verbose": "false"}
    assert captured["cache"]["default"] is True
    assert captured["verbose"]["default"] is False


def test_password_prompt_used(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(True))
    monkeypatch.setattr(questionary, "text", _never_ask("должен использоваться password"))
    captured: dict[str, object] = {}

    def fake_password(message: str, **kwargs: object) -> object:
        captured.update(message=message, **kwargs)

        class _Question:
            def ask(self) -> str:
                return "секрет"

        return _Question()

    monkeypatch.setattr(questionary, "password", fake_password)
    values = ask_variables([TemplateVariable(name="token", kind="password", prompt="Токен")], {})
    assert values == {"token": "секрет"}
    assert captured["message"] == "Токен"


def test_int_prompt_parses_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(True))
    monkeypatch.setattr(questionary, "select", _never_ask("должен использоваться text"))

    def fake_text(message: str, **kwargs: object) -> object:
        class _Question:
            def ask(self) -> str:
                return "42"

        return _Question()

    monkeypatch.setattr(questionary, "text", fake_text)
    values = ask_variables([TemplateVariable(name="port", kind="int")], {})
    assert values == {"port": "42"}


def test_int_prompt_invalid_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(True))

    def fake_text(message: str, **kwargs: object) -> object:
        class _Question:
            def ask(self) -> str:
                return "abc"

        return _Question()

    monkeypatch.setattr(questionary, "text", fake_text)
    with pytest.raises(InvalidPresetValueException) as exc_info:
        ask_variables([TemplateVariable(name="port", kind="int")], {})
    assert str(exc_info.value).startswith("Некорректное значение --set port=...")


def test_int_preset_parses(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(questionary, "text", _never_ask("prompt должен быть пропущен"))
    specs = [TemplateVariable(name="port", kind="int")]
    assert ask_variables(specs, {"port": "8080"}) == {"port": "8080"}


def test_float_preset_parses(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(questionary, "text", _never_ask("prompt должен быть пропущен"))
    specs = [TemplateVariable(name="rate", kind="float")]
    assert ask_variables(specs, {"rate": "1.5"}) == {"rate": "1.5"}


def test_int_preset_invalid_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(False))
    with pytest.raises(InvalidPresetValueException) as exc_info:
        ask_variables([TemplateVariable(name="port", kind="int")], {"port": "abc"})
    assert str(exc_info.value).startswith("Некорректное значение --set port=...")


def test_choice_preset_not_in_options_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(False))
    specs = [TemplateVariable(name="env", kind="choice", options=["a", "b"])]
    with pytest.raises(InvalidPresetValueException):
        ask_variables(specs, {"env": "c"})


def test_confirm_preset_membership(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(False))
    specs = [TemplateVariable(name="cache", kind="confirm")]
    assert ask_variables(specs, {"cache": "true"}) == {"cache": "true"}
    assert ask_variables(specs, {"cache": "false"}) == {"cache": "false"}
    with pytest.raises(InvalidPresetValueException):
        ask_variables(specs, {"cache": "yes"})


def test_kind_default_in_non_tty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(False))
    specs = [
        TemplateVariable(name="env", kind="choice", options=["a", "b"], default="b"),
        TemplateVariable(name="cache", kind="confirm", default="true"),
    ]
    assert ask_variables(specs, {}) == {"env": "b", "cache": "true"}


def test_nontty_template_default_renders(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(False))
    specs = [
        TemplateVariable(name="artifact_id", default="sod-sample-service"),
        TemplateVariable(
            name="slug", default="{{ artifact_id.replace('sod-', '').split('-') | first }}"
        ),
    ]
    values = ask_variables(specs, {})
    assert values == {"artifact_id": "sod-sample-service", "slug": "sample"}


def test_nontty_unknown_variable_in_default_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(False))
    specs = [TemplateVariable(name="a", default="{{ missing }}-x")]
    with pytest.raises(DefaultRenderException, match=re.escape("default переменной 'a'")):
        ask_variables(specs, {})


def test_preset_overrides_default_without_rendering(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(False))
    specs = [TemplateVariable(name="a", default="{{ missing }}")]
    assert ask_variables(specs, {"a": "zzz"}) == {"a": "zzz"}


def test_interactive_text_prompt_receives_rendered_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(True))
    captured: dict[str, object] = {}

    def fake_text(message: str, **kwargs: object) -> object:
        captured.update(message=message, **kwargs)
        default = kwargs.get("default", "")

        class _Question:
            def ask(self) -> str:
                return str(default)

        return _Question()

    monkeypatch.setattr(questionary, "text", fake_text)
    specs = [
        TemplateVariable(name="b", default="bee"),
        TemplateVariable(name="a", default="{{ b }}!"),
    ]
    values = ask_variables(specs, {})
    assert values == {"b": "bee", "a": "bee!"}
    assert captured["default"] == "bee!"


def test_int_default_stays_literal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(False))
    specs = [TemplateVariable(name="port", kind="int", default="{{ missing }}")]
    assert ask_variables(specs, {}) == {"port": "{{ missing }}"}


def test_confirm_default_not_rendered(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(False))
    specs = [TemplateVariable(name="cache", kind="confirm", default="true")]
    assert ask_variables(specs, {}) == {"cache": "true"}


def test_choice_default_renders_and_validates(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(False))
    specs = [
        TemplateVariable(name="suffix", default="dev"),
        TemplateVariable(
            name="env", kind="choice", options=["dev", "prod"], default="{{ suffix }}"
        ),
    ]
    assert ask_variables(specs, {}) == {"suffix": "dev", "env": "dev"}


class _FakeAsk:
    def __init__(self, value: str | list[str] | None) -> None:
        self._value = value

    def ask(self) -> str | list[str] | None:
        return self._value


MULTISELECT_SPEC = TemplateVariable(
    name="required_services", kind="multiselect", options=["a", "b", "c"]
)


def test_preset_string_split_trim_dedup_options_order() -> None:
    assert _validate_multiselect_value(MULTISELECT_SPEC, "b, a, b") == ["a", "b"]


def test_preset_empty_string_yields_empty_list() -> None:
    assert _validate_multiselect_value(MULTISELECT_SPEC, "") == []


def test_preset_list_normalized() -> None:
    assert _validate_multiselect_value(MULTISELECT_SPEC, ["b"]) == ["b"]


def test_preset_item_outside_options_raises() -> None:
    with pytest.raises(InvalidPresetValueException, match="допустимые варианты: a, b, c"):
        _validate_multiselect_value(MULTISELECT_SPEC, "a,чужой")


def test_non_tty_uses_list_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(False))
    v = ask_variables(
        [
            TemplateVariable(
                name="required_services",
                kind="multiselect",
                options=["a", "b"],
                default=["b"],
            )
        ],
        {},
    )
    assert v == {"required_services": ["b"]}


def test_non_tty_list_default_normalized(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(False))
    v = ask_variables(
        [
            TemplateVariable(
                name="required_services",
                kind="multiselect",
                options=["a", "b"],
                default=["b", "b"],
            )
        ],
        {},
    )
    assert v == {"required_services": ["b"]}


def test_non_tty_without_default_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(False))
    with pytest.raises(MissingVariableValueException):
        ask_variables([MULTISELECT_SPEC], {})


def test_interactive_checkbox_answer_normalized(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(True))
    captured: dict[str, object] = {}

    def fake_checkbox(message: str, **kwargs: object) -> object:
        captured.update(message=message, **kwargs)
        return _FakeAsk(["b", "a"])

    monkeypatch.setattr(questionary, "checkbox", fake_checkbox)
    assert ask_variables([MULTISELECT_SPEC], {}) == {"required_services": ["a", "b"]}
    assert captured["choices"] == ["a", "b", "c"]


def test_interactive_empty_selection_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(True))

    def fake_checkbox(message: str, **kwargs: object) -> object:
        return _FakeAsk([])

    monkeypatch.setattr(questionary, "checkbox", fake_checkbox)
    assert ask_variables([MULTISELECT_SPEC], {}) == {"required_services": []}


def test_interactive_cancelled_checkbox_raises_keyboard_interrupt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(True))

    def fake_checkbox(message: str, **kwargs: object) -> object:
        return _FakeAsk(None)

    monkeypatch.setattr(questionary, "checkbox", fake_checkbox)
    with pytest.raises(KeyboardInterrupt):
        ask_variables([MULTISELECT_SPEC], {})


def test_multiselect_preset_parsed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", FakeStdin(False))
    assert ask_variables([MULTISELECT_SPEC], {"required_services": "c, a"}) == {
        "required_services": ["a", "c"]
    }
