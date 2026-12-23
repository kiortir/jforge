import pytest

import questionary

from jforge.cli.prompts.repository.entrypoint import select_registered_repository
from jforge.dto.config.repository import GitRepositoryMeta, LocalRepositoryMeta


def test_select_registered_repository(tmp_path, monkeypatch):
    meta = GitRepositoryMeta(url="https://x/y.git", description="My repo")
    other = LocalRepositoryMeta(path=tmp_path / "tpl")
    captured = {}

    class FakeSelect:
        def __init__(self, message, **kwargs):
            captured.update(message=message, choices=kwargs["choices"])

        def ask(self):
            return meta

    monkeypatch.setattr(questionary, "select", lambda *a, **k: FakeSelect(*a, **k))
    assert select_registered_repository([meta, other]) is meta
    assert captured["choices"][0].title == "My repo"


def test_select_registered_repository_git_title_falls_back_to_url(monkeypatch):
    meta = GitRepositoryMeta(url="https://x/y.git")
    captured = {}

    class FakeSelect:
        def __init__(self, message, **kwargs):
            captured.update(choices=kwargs["choices"])

        def ask(self):
            return meta

    monkeypatch.setattr(questionary, "select", lambda *a, **k: FakeSelect(*a, **k))
    assert select_registered_repository([meta]) is meta
    assert captured["choices"][0].title == "https://x/y.git"


def test_select_registered_repository_local_title_uses_path(tmp_path, monkeypatch):
    meta = LocalRepositoryMeta(path=tmp_path / "tpl")
    captured = {}

    class FakeSelect:
        def __init__(self, message, **kwargs):
            captured.update(choices=kwargs["choices"])

        def ask(self):
            return meta

    monkeypatch.setattr(questionary, "select", lambda *a, **k: FakeSelect(*a, **k))
    assert select_registered_repository([meta]) is meta
    assert captured["choices"][0].title == str(meta.path)


def test_select_registered_repository_cancelled(monkeypatch):
    class FakeSelect:
        def __init__(self, message, **kwargs):
            pass

        def ask(self):
            return None

    monkeypatch.setattr(questionary, "select", lambda *a, **k: FakeSelect(*a, **k))
    with pytest.raises(KeyboardInterrupt):
        select_registered_repository([])
