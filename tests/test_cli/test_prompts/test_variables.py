import questionary
import pytest

from jforge.cli.prompts.variables import ask_variables
from jforge.dto.template.manifest import TemplateVariable
from jforge.exceptions.prompt import MissingVariableValueException, UnknownVariableException


class FakeStdin:
    def __init__(self, tty: bool):
        self._tty = tty

    def isatty(self):
        return self._tty


def test_preset_skips_prompt(monkeypatch):
    monkeypatch.setattr(
        questionary, "text", lambda *a, **k: pytest.fail("prompt должен быть пропущен")
    )
    assert ask_variables([TemplateVariable(name="a")], {"a": "1"}) == {"a": "1"}


def test_unknown_preset_key_raises(monkeypatch):
    monkeypatch.setattr("sys.stdin", FakeStdin(False))
    with pytest.raises(UnknownVariableException):
        ask_variables([TemplateVariable(name="a")], {"b": "1"})


def test_nontty_uses_default(monkeypatch):
    monkeypatch.setattr("sys.stdin", FakeStdin(False))
    assert ask_variables([TemplateVariable(name="a", default="x")], {}) == {"a": "x"}


def test_nontty_missing_default_raises(monkeypatch):
    monkeypatch.setattr("sys.stdin", FakeStdin(False))
    with pytest.raises(MissingVariableValueException):
        ask_variables([TemplateVariable(name="a")], {})


def test_interactive_prompt_uses_prompt_and_default(monkeypatch):
    monkeypatch.setattr("sys.stdin", FakeStdin(True))
    captured = {}

    def fake_text(message, **kwargs):
        captured.update(message=message, **kwargs)

        class _Question:
            def ask(self):
                return "typed"

        return _Question()

    monkeypatch.setattr(questionary, "text", fake_text)
    values = ask_variables(
        [TemplateVariable(name="svc", prompt="Название", default="d")], {}
    )
    assert values == {"svc": "typed"}
    assert captured["message"] == "Название"
    assert captured["default"] == "d"


def test_cancelled_prompt_raises_keyboard_interrupt(monkeypatch):
    monkeypatch.setattr("sys.stdin", FakeStdin(True))

    def fake_text(message, **kwargs):
        class _Question:
            def ask(self):
                return None

        return _Question()

    monkeypatch.setattr(questionary, "text", fake_text)
    with pytest.raises(KeyboardInterrupt):
        ask_variables([TemplateVariable(name="a")], {})
