from pathlib import Path

import pytest

from jforge.config.app_dirs import AppDirs


def test_data_dir_comes_from_platformdirs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_user_data_dir(app_name: str) -> str:
        del app_name
        return str(tmp_path / "data")

    monkeypatch.setattr("jforge.config.app_dirs.user_data_dir", fake_user_data_dir)
    assert AppDirs().data_dir == tmp_path / "data"
