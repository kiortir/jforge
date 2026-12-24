import questionary
import pytest

from jforge.cli.prompts.trust import ask_consent

_CHOICE_LABELS = ["Да (запомнить)", "Да (один раз)", "Нет"]


def _fake_select(answer, captured):
    def fake_select(message, **kwargs):
        captured.update(message=message, **kwargs)

        class _Question:
            def ask(self):
                return answer

        return _Question()

    return fake_select


def test_ask_consent_remember(monkeypatch):
    captured = {}
    monkeypatch.setattr(
        questionary, "select", _fake_select("Да (запомнить)", captured)
    )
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


def test_ask_consent_once(monkeypatch):
    captured = {}
    monkeypatch.setattr(questionary, "select", _fake_select("Да (один раз)", captured))
    decision = ask_consent("demo", "local-id", ["plugins/hooks.py"], ["network"])
    assert decision == "once"
    assert captured["choices"] == _CHOICE_LABELS


def test_ask_consent_deny(monkeypatch):
    captured = {}
    monkeypatch.setattr(questionary, "select", _fake_select("Нет", captured))
    decision = ask_consent("demo", "local-id", ["plugins/hooks.py"], [])
    assert decision == "deny"
    # Without declared capabilities the prompt names the absence explicitly.
    assert "Возможности: нет." in captured["message"]


def test_ask_consent_cancel_interrupts(monkeypatch):
    captured = {}

    def fake_select(message, **kwargs):
        captured.update(message=message, **kwargs)

        class _Question:
            def ask(self):
                return None

        return _Question()

    monkeypatch.setattr(questionary, "select", fake_select)
    with pytest.raises(KeyboardInterrupt):
        ask_consent("demo", "local-id", ["plugins/hooks.py"], ["network"])
