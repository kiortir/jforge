from collections.abc import Callable

import pytest
import questionary

from jforge.cli.prompts.trust import ask_consent

_CHOICE_LABELS = ["Да (запомнить)", "Да (один раз)", "Нет"]


def _fake_select(answer: str | None, captured: dict[str, str | list[str]]) -> Callable[..., object]:
    def fake_select(message: str, **kwargs: str | list[str]) -> object:
        captured.update(message=message, **kwargs)

        class _Question:
            def ask(self) -> str | None:
                return answer

        return _Question()

    return fake_select


def test_ask_consent_remember(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, str | list[str]] = {}
    monkeypatch.setattr(questionary, "select", _fake_select("Да (запомнить)", captured))
    decision = ask_consent(
        "demo",
        "https://git.example/team/template.git",
        ["plugins/hooks.py", "plugins/util.py"],
        ["network"],
    )
    assert decision == "remember"
    assert captured["message"] == (
        "Шаблон 'demo' из 'https://git.example/team/template.git' "
        "содержит исполняемый код: plugins/hooks.py, plugins/util.py. "
        "Возможности: network. "
        "Плагину передаются значения переменных (кроме password). "
        "Доверять и выполнить?"
    )
    assert captured["choices"] == _CHOICE_LABELS


def test_ask_consent_once(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, str | list[str]] = {}
    monkeypatch.setattr(questionary, "select", _fake_select("Да (один раз)", captured))
    decision = ask_consent("demo", "local-id", ["plugins/hooks.py"], ["network"])
    assert decision == "once"
    assert captured["choices"] == _CHOICE_LABELS


def test_ask_consent_deny(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, str | list[str]] = {}
    monkeypatch.setattr(questionary, "select", _fake_select("Нет", captured))
    decision = ask_consent("demo", "local-id", [], [])
    assert decision == "deny"
    # Empty plugin list and absent capabilities both render the explicit "нет".
    assert "содержит исполняемый код: нет." in captured["message"]
    assert "Возможности: нет." in captured["message"]


def test_ask_consent_cancel_interrupts(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, str | list[str]] = {}
    monkeypatch.setattr(questionary, "select", _fake_select(None, captured))
    with pytest.raises(KeyboardInterrupt):
        ask_consent("demo", "local-id", ["plugins/hooks.py"], ["network"])
