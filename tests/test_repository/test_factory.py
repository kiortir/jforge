from pathlib import Path
from typing import cast

import pytest

from jforge.dto.config.repository import (
    GitRepositoryMeta,
    LocalRepositoryMeta,
    RepositoryMeta,
    TemplateRepositoryMeta,
)
from jforge.repository.template.factory import open_repository
from jforge.repository.template.impl.git_ import GitTemplateRepository
from jforge.repository.template.impl.local import LocalTemplateRepository


def test_factory_returns_local(tmp_path: Path) -> None:
    source = tmp_path / "tpl"
    source.mkdir()
    repository = open_repository(LocalRepositoryMeta(path=source), tmp_path / "data")
    assert isinstance(repository, LocalTemplateRepository)


def test_factory_returns_git(tmp_path: Path) -> None:
    repository = open_repository(
        GitRepositoryMeta(url="https://example.com/x.git"), tmp_path / "data"
    )
    assert isinstance(repository, GitTemplateRepository)


def test_factory_rejects_unknown_meta(tmp_path: Path) -> None:
    with pytest.raises(TypeError, match="Неизвестный тип репозитория"):
        open_repository(cast(RepositoryMeta, TemplateRepositoryMeta()), tmp_path / "data")
