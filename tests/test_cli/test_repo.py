import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from jforge.dto.config.repository import LocalRepositoryMeta
from jforge.main import app


@pytest.fixture
def config_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    def fake_user_data_dir(app_name: str) -> str:
        return str(tmp_path / "data")

    monkeypatch.setattr("jforge.config.local_config.user_data_dir", fake_user_data_dir)
    return tmp_path / "data"


def test_add_persists_repository(
    config_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "tpl"
    source.mkdir()
    meta = LocalRepositoryMeta(path=source)
    monkeypatch.setattr("jforge.cli.commands.repo.select_repo", lambda: meta)
    result = CliRunner().invoke(app, ["repo", "add"])
    assert result.exit_code == 0, result.output
    assert "Репозиторий добавлен" in result.output
    config = json.loads((config_dir / "config.json").read_text(encoding="utf-8"))
    assert config["repositories"][0]["path"] == str(source)


def test_add_duplicate_fails(
    config_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "tpl"
    source.mkdir()
    meta = LocalRepositoryMeta(path=source)
    monkeypatch.setattr("jforge.cli.commands.repo.select_repo", lambda: meta)
    CliRunner().invoke(app, ["repo", "add"])
    result = CliRunner().invoke(app, ["repo", "add"])
    assert result.exit_code == 1
    assert "уже добавлен" in result.output
