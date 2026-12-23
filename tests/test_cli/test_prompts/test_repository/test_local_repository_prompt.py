import pytest

import jforge.cli.prompts.repository.local_repository_prompt as lrp
from jforge.cli.prompts.repository.local_repository_prompt import LocalRepositoryPrompt


def _q(value):
    return type("Q", (), {"ask": lambda self: value})()


def test_local_prompt_resolves_relative_path(tmp_path, monkeypatch):
    (tmp_path / "tpl").mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(lrp.questionary, "path", lambda *a, **k: _q("./tpl"))
    meta = LocalRepositoryPrompt().ask()
    assert meta.path.is_absolute()
    assert meta.path == (tmp_path / "tpl").resolve()


def test_local_prompt_cancelled_raises_keyboard_interrupt(monkeypatch):
    monkeypatch.setattr(lrp.questionary, "path", lambda *a, **k: _q(None))
    with pytest.raises(KeyboardInterrupt):
        LocalRepositoryPrompt().ask()
