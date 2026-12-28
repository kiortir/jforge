"""Wiring tests for the CLI composition root (``jforge.cli.dependencies``)."""

from pathlib import Path

import pytest

from jforge.cli.dependencies import (
    Dependencies,
    build_config_manager,
    build_dependencies,
)
from jforge.config.local_config import LocalConfigManager
from jforge.config.trust import TrustManager
from jforge.plugins.runner import PluginRunner
from jforge.service.generation import GenerationService
from jforge.service.repository_manager import RepositoryManager


@pytest.fixture
def config_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    def fake_user_data_dir(_app_name: str) -> str:
        return str(tmp_path / "data")

    monkeypatch.setattr("jforge.config.local_config.user_data_dir", fake_user_data_dir)
    return tmp_path / "data"


def test_build_config_manager_reads_user_data_dir(config_dir: Path) -> None:
    manager = build_config_manager()

    assert isinstance(manager, LocalConfigManager)
    assert manager.data_dir == config_dir


def test_build_dependencies_wires_one_shared_config(config_dir: Path) -> None:
    del config_dir

    deps = build_dependencies()

    assert isinstance(deps, Dependencies)
    assert isinstance(deps.config_manager, LocalConfigManager)
    assert isinstance(deps.repository_manager, RepositoryManager)
    assert isinstance(deps.generation_service, GenerationService)
    assert isinstance(deps.trust_manager, TrustManager)
    assert isinstance(deps.plugin_runner, PluginRunner)
    # One config instance flows through every component built from it.
    assert deps.repository_manager.config_manager is deps.config_manager
    assert deps.generation_service.repository_manager is deps.repository_manager


def test_dependencies_is_frozen(config_dir: Path) -> None:
    del config_dir

    deps = build_dependencies()

    with pytest.raises(AttributeError):
        setattr(deps, "config_manager", LocalConfigManager())


def test_trust_manager_shares_config_data_dir(config_dir: Path) -> None:
    del config_dir

    deps = build_dependencies()

    # trust.json must live in the same data dir as config.json.
    assert deps.trust_manager.data_dir == deps.config_manager.data_dir
