from collections.abc import Iterator
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from jforge.config import LocalConfigManager
from jforge.dto.config import GitRepositoryMeta, LocalConfig


@pytest.fixture
def temp_dir() -> Iterator[Path]:
    with TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


@pytest.fixture
def manager(temp_dir: Path, monkeypatch: pytest.MonkeyPatch) -> LocalConfigManager:
    def fake_user_data_dir(_appname: str) -> str:
        return str(temp_dir)

    monkeypatch.setattr(
        "jforge.config.local_config.user_data_dir",
        fake_user_data_dir,
    )
    return LocalConfigManager()


def test_config_creates_file_with_defaults(manager: LocalConfigManager, temp_dir: Path) -> None:
    config = manager.config
    assert config.repositories == []
    assert (temp_dir / "config.json").exists()


def test_config_loads_existing_file(temp_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    existing = LocalConfig(repositories=[GitRepositoryMeta(url="https://example.com")])
    (temp_dir / "config.json").write_text(existing.model_dump_json())

    def fake_user_data_dir(_appname: str) -> str:
        return str(temp_dir)

    monkeypatch.setattr(
        "jforge.config.local_config.user_data_dir",
        fake_user_data_dir,
    )
    manager = LocalConfigManager()
    config = manager.config

    assert len(config.repositories) == 1
    assert isinstance(config.repositories[0], GitRepositoryMeta)
    assert config.repositories[0].url == "https://example.com"


def test_save_persists_changes(manager: LocalConfigManager, temp_dir: Path) -> None:
    manager.config.repositories.append(
        GitRepositoryMeta(url="https://github.com/test", description="Test")
    )
    manager.save(manager.config)

    loaded = LocalConfig.model_validate_json((temp_dir / "config.json").read_text())
    assert len(loaded.repositories) == 1
    assert loaded.repositories[0].description == "Test"


def test_config_file_is_utf8_encoded(manager: LocalConfigManager, temp_dir: Path) -> None:
    manager.config.repositories.append(
        GitRepositoryMeta(url="https://пример.тест", description="Тестовые шаблоны")
    )
    manager.save(manager.config)

    # On non-UTF-8 locales (e.g. cp1251) an unencoded write_text produces
    # bytes that must not silently depend on the machine locale.
    raw = (temp_dir / "config.json").read_bytes().decode("utf-8")
    assert "Тестовые шаблоны" in raw


def test_config_lazy_loaded(manager: LocalConfigManager) -> None:
    # getattr keeps the private-state assertion while avoiding direct protected
    # member access from outside the class (reportPrivateUsage).
    assert getattr(manager, "_config") is None
    _ = manager.config
    assert getattr(manager, "_config") is not None
