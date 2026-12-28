from pathlib import Path

import pytest
from typer.testing import CliRunner

from jforge.main import app
from jforge.repository.template.impl.git_ import write_marker
from jforge.service.cache import git_cache_id


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    def fake_user_data_dir(_app_name: str) -> str:
        return str(tmp_path / "data")

    monkeypatch.setattr("jforge.config.app_dirs.user_data_dir", fake_user_data_dir)
    return tmp_path / "data"


def _make_entry(data_dir: Path, url: str, branch: str | None, size: int = 0) -> Path:
    """Seed a fake cache entry (marker + optional junk file) without git."""
    path = data_dir / "git" / str(git_cache_id(url, branch))
    path.mkdir(parents=True)
    write_marker(path, url, branch)
    if size:
        _ = (path / "junk.bin").write_bytes(b"x" * size)
    return path


def test_cache_list_empty_outputs_кэш_пуст(data_dir: Path) -> None:
    del data_dir

    result = CliRunner().invoke(app, ["cache", "list"])

    assert result.exit_code == 0, result.output
    assert "Кэш пуст" in result.output


def test_cache_list_shows_url_branch_and_size(data_dir: Path) -> None:
    url = "https://example.com/repo.git"
    _ = _make_entry(data_dir, url, "dev", size=1034)

    result = CliRunner().invoke(app, ["cache", "list"])

    assert result.exit_code == 0, result.output
    # 1034 junk bytes + the marker file = 1090 B, which renders as "1.1 KB".
    assert f"{git_cache_id(url, 'dev')}  {url}#dev  1.1 KB" in result.output


def test_cache_clean_all(data_dir: Path) -> None:
    _ = _make_entry(data_dir, "https://example.com/a.git", None)
    _ = _make_entry(data_dir, "https://example.com/b.git", "dev")

    result = CliRunner().invoke(app, ["cache", "clean"])

    assert result.exit_code == 0, result.output
    assert "Кэш очищен (удалено записей: 2)" in result.output
    assert not (data_dir / "git").exists()


def test_cache_clean_by_url_branch(data_dir: Path) -> None:
    url = "https://example.com/repo.git"
    dev = _make_entry(data_dir, url, "dev")
    main = _make_entry(data_dir, url, "main")

    result = CliRunner().invoke(app, ["cache", "clean", f"{url}#dev"])

    assert result.exit_code == 0, result.output
    assert "Удалено записей: 1" in result.output
    assert not dev.exists()
    assert main.exists()


def test_cache_clean_unknown_key_exits_1(data_dir: Path) -> None:
    del data_dir

    result = CliRunner().invoke(app, ["cache", "clean", "nope"])

    assert result.exit_code == 1
    assert "Записи не найдены: nope" in result.output


def test_cache_clean_empty_branch_fragment_exits_1(data_dir: Path) -> None:
    url = "https://example.com/repo.git"
    kept = _make_entry(data_dir, url, None)

    result = CliRunner().invoke(app, ["cache", "clean", f"{url}#"])

    assert result.exit_code == 1
    assert f"Записи не найдены: {url}#" in result.output
    assert kept.exists()  # a malformed key deletes nothing
