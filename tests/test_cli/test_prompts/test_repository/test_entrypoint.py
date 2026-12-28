from pathlib import Path
from typing import Any

import pytest
import questionary

from jforge.cli.prompts.repository.entrypoint import select_registered_repository
from jforge.dto.config.repository import GitRepositoryMeta, LocalRepositoryMeta


def test_select_registered_repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    meta = GitRepositoryMeta(url="https://x/y.git", description="My repo")
    other = LocalRepositoryMeta(path=tmp_path / "tpl")
    captured: dict[str, Any] = {}

    class FakeSelect:
        def __init__(self, message: str, **kwargs: Any) -> None:
            captured.update(message=message, choices=kwargs["choices"])

        def ask(self) -> GitRepositoryMeta:
            return meta

    def fake_select(*args: Any, **kwargs: Any) -> FakeSelect:
        return FakeSelect(*args, **kwargs)

    monkeypatch.setattr(questionary, "select", fake_select)
    assert select_registered_repository([meta, other]) is meta
    assert captured["choices"][0].title == "My repo"


def test_select_registered_repository_git_title_falls_back_to_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    meta = GitRepositoryMeta(url="https://x/y.git")
    captured: dict[str, Any] = {}

    class FakeSelect:
        def __init__(self, message: str, **kwargs: Any) -> None:
            captured.update(choices=kwargs["choices"])

        def ask(self) -> GitRepositoryMeta:
            return meta

    def fake_select(*args: Any, **kwargs: Any) -> FakeSelect:
        return FakeSelect(*args, **kwargs)

    monkeypatch.setattr(questionary, "select", fake_select)
    assert select_registered_repository([meta]) is meta
    assert captured["choices"][0].title == "https://x/y.git"


def test_select_registered_repository_local_title_uses_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    meta = LocalRepositoryMeta(path=tmp_path / "tpl")
    captured: dict[str, Any] = {}

    class FakeSelect:
        def __init__(self, message: str, **kwargs: Any) -> None:
            captured.update(choices=kwargs["choices"])

        def ask(self) -> LocalRepositoryMeta:
            return meta

    def fake_select(*args: Any, **kwargs: Any) -> FakeSelect:
        return FakeSelect(*args, **kwargs)

    monkeypatch.setattr(questionary, "select", fake_select)
    assert select_registered_repository([meta]) is meta
    assert captured["choices"][0].title == str(meta.path)


def test_select_registered_repository_cancelled(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeSelect:
        def __init__(self, message: str, **kwargs: Any) -> None:
            pass

        def ask(self) -> None:
            return None

    def fake_select(*args: Any, **kwargs: Any) -> FakeSelect:
        return FakeSelect(*args, **kwargs)

    monkeypatch.setattr(questionary, "select", fake_select)
    with pytest.raises(KeyboardInterrupt):
        select_registered_repository([])
