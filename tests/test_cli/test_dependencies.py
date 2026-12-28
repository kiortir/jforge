"""Wiring tests for the CLI composition root (``jforge.cli.dependencies``)."""

from pathlib import Path

import pytest

from jforge.cli.dependencies import (
    Dependencies,
    build_app_dirs,
    build_dependencies,
)
from jforge.config.app_dirs import AppDirs
from jforge.config.trust import TrustManager
from jforge.plugins.runner import PluginRunner
from jforge.service.generation import GenerationService


@pytest.fixture
def config_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    def fake_user_data_dir(_app_name: str) -> str:
        return str(tmp_path / "data")

    monkeypatch.setattr("jforge.config.app_dirs.user_data_dir", fake_user_data_dir)
    return tmp_path / "data"


def test_build_app_dirs_reads_user_data_dir(config_dir: Path) -> None:
    dirs = build_app_dirs()

    assert isinstance(dirs, AppDirs)
    assert dirs.data_dir == config_dir


def test_build_dependencies_wires_components(config_dir: Path) -> None:
    del config_dir

    deps = build_dependencies()

    assert isinstance(deps, Dependencies)
    assert isinstance(deps.app_dirs, AppDirs)
    assert isinstance(deps.generation_service, GenerationService)
    assert isinstance(deps.trust_manager, TrustManager)
    assert isinstance(deps.plugin_runner, PluginRunner)
    # One data dir flows through every component built from it.
    assert deps.trust_manager.data_dir == deps.app_dirs.data_dir


def test_dependencies_is_frozen(config_dir: Path) -> None:
    del config_dir

    deps = build_dependencies()

    with pytest.raises(AttributeError):
        setattr(deps, "app_dirs", AppDirs())


def test_trust_manager_shares_app_dirs_data_dir(config_dir: Path) -> None:
    del config_dir

    deps = build_dependencies()

    # trust.json must live in the same data dir as the git cache.
    assert deps.trust_manager.data_dir == deps.app_dirs.data_dir
