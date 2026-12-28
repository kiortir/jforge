from pathlib import Path
from typing import Any

import pytest

import jforge.cli.prompts.repository.local_repository_prompt as lrp
from jforge.cli.prompts.repository.local_repository_prompt import LocalRepositoryPrompt


class _FakeQuestion:
    """Minimal questionary stand-in returning a fixed answer."""

    def __init__(self, answer: str | None) -> None:
        self._answer: str | None = answer

    def ask(self) -> str | None:
        return self._answer


def test_local_prompt_resolves_relative_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "tpl").mkdir()
    monkeypatch.chdir(tmp_path)

    def fake_path(*args: Any, **kwargs: Any) -> _FakeQuestion:
        return _FakeQuestion("./tpl")

    monkeypatch.setattr(lrp.questionary, "path", fake_path)
    meta = LocalRepositoryPrompt().ask()
    assert meta.path.is_absolute()
    assert meta.path == (tmp_path / "tpl").resolve()


def test_local_prompt_cancelled_raises_keyboard_interrupt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_path(*args: Any, **kwargs: Any) -> _FakeQuestion:
        return _FakeQuestion(None)

    monkeypatch.setattr(lrp.questionary, "path", fake_path)
    with pytest.raises(KeyboardInterrupt):
        LocalRepositoryPrompt().ask()
