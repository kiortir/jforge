from datetime import datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

from jforge.dto.config import TrustEntry, TrustStore
from jforge.main import app


@pytest.fixture
def config_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    def fake_user_data_dir(_app_name: str) -> str:
        return str(tmp_path / "data")

    monkeypatch.setattr("jforge.config.app_dirs.user_data_dir", fake_user_data_dir)
    return tmp_path / "data"


def _seed_trust(config_dir: Path, entries: list[TrustEntry]) -> None:
    config_dir.mkdir(parents=True, exist_ok=True)
    store = TrustStore(entries=entries)
    _ = (config_dir / "trust.json").write_text(store.model_dump_json(), encoding="utf-8")


def test_trust_list_empty(config_dir: Path) -> None:
    del config_dir

    result = CliRunner().invoke(app, ["trust", "list"])
    assert result.exit_code == 0, result.output
    assert "Доверенных шаблонов нет" in result.output


def test_trust_list_shows_entry(config_dir: Path) -> None:
    entry = TrustEntry(
        identity="git|https://example.com/repo.git|main",
        plugin_hash="a" * 64,
        created_at=datetime(2026, 5, 17, 12, 30, 0),
    )
    _seed_trust(config_dir, [entry])
    result = CliRunner().invoke(app, ["trust", "list"])
    assert result.exit_code == 0, result.output
    assert "git|https://example.com/repo.git|main — aaaaaaaa (с 2026-05-17)" in result.output


def test_trust_revoke_ok(config_dir: Path) -> None:
    identity = "git|https://example.com/repo.git|main"
    entries = [
        TrustEntry(identity=identity, plugin_hash="a" * 64, created_at=datetime(2026, 5, 17)),
        TrustEntry(identity=identity, plugin_hash="b" * 64, created_at=datetime(2026, 6, 1)),
    ]
    _seed_trust(config_dir, entries)
    result = CliRunner().invoke(app, ["trust", "revoke", identity])
    assert result.exit_code == 0, result.output
    assert f"Доверие отозвано: {identity} (записей: 2)" in result.output
    remaining = TrustStore.model_validate_json(
        (config_dir / "trust.json").read_text(encoding="utf-8")
    )
    assert remaining.entries == []


def test_trust_revoke_missing_exits_1(config_dir: Path) -> None:
    identity = "git|https://missing.example/repo.git|dev"
    result = CliRunner().invoke(app, ["trust", "revoke", identity])
    assert result.exit_code == 1
    assert f"Доверие не найдено: {identity}" in result.output
    assert not (config_dir / "trust.json").exists()
