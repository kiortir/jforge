import os
import stat
import sys
from pathlib import Path

import pytest

from jforge.dto.config.repository import LocalRepositoryMeta
from jforge.exceptions.repository import TemplateSourceNotFoundException
from jforge.repository.template.impl.local import LocalTemplateRepository

# (template source folder, cache data folder) built by `layout`.
Layout = tuple[Path, Path]


@pytest.fixture
def layout(tmp_path: Path) -> Layout:
    source = tmp_path / "source"
    (source / "src").mkdir(parents=True)
    (source / "manifest.yml").write_text("meta:\n  name: t\n", encoding="utf-8")
    (source / "src" / "app.py.txt").write_text("name={{ service_name }}\n", encoding="utf-8")
    return source, tmp_path / "data"


def snapshot(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file()
    }


def test_first_entry_populates_cache_and_yields_temp_copy(layout: Layout) -> None:
    source, data_dir = layout
    meta = LocalRepositoryMeta(path=source)
    with LocalTemplateRepository(meta, data_dir) as template:
        cache = data_dir / "local" / str(meta.id)
        assert cache.is_dir()
        assert (cache / "src" / "app.py.txt").exists()
        assert template.path != cache
        assert (template.path / "src" / "app.py.txt").exists()


def test_source_untouched_after_context(layout: Layout) -> None:
    source, data_dir = layout
    before = snapshot(source)
    with LocalTemplateRepository(LocalRepositoryMeta(path=source), data_dir):
        pass
    assert snapshot(source) == before


def test_refresh_picks_up_source_changes(layout: Layout) -> None:
    source, data_dir = layout
    meta = LocalRepositoryMeta(path=source)
    with LocalTemplateRepository(meta, data_dir):
        pass
    (source / "src" / "app.py.txt").write_text("updated\n", encoding="utf-8")
    with LocalTemplateRepository(meta, data_dir) as template:
        assert (template.path / "src" / "app.py.txt").read_text(encoding="utf-8") == "updated\n"


def test_temp_copy_removed_after_exit(layout: Layout) -> None:
    source, data_dir = layout
    meta = LocalRepositoryMeta(path=source)
    with LocalTemplateRepository(meta, data_dir) as template:
        temp = template.path
    assert not temp.exists()


def test_git_directory_excluded_from_temp_copy(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / ".git").mkdir()
    (source / ".git" / "HEAD").write_text("ref\n", encoding="utf-8")
    (source / "file.txt").write_text("x", encoding="utf-8")
    meta = LocalRepositoryMeta(path=source)
    with LocalTemplateRepository(meta, tmp_path / "data") as template:
        assert not (template.path / ".git").exists()
        assert (template.path / "file.txt").exists()


def test_cache_keeps_git_folder(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / ".git").mkdir()
    (source / ".git" / "HEAD").write_text("ref\n", encoding="utf-8")
    (source / "file.txt").write_text("x", encoding="utf-8")
    meta = LocalRepositoryMeta(path=source)
    data_dir = tmp_path / "data"
    with LocalTemplateRepository(meta, data_dir):
        cache = data_dir / "local" / str(meta.id)
        assert (cache / ".git").exists()
        assert (cache / ".git" / "HEAD").exists()
        assert (cache / "file.txt").exists()


def test_missing_source_raises(layout: Layout) -> None:
    _source, data_dir = layout
    meta = LocalRepositoryMeta(path=data_dir / "nope")
    with pytest.raises(TemplateSourceNotFoundException):
        with LocalTemplateRepository(meta, data_dir):
            pass


def test_exit_cleanup_failure_does_not_mask_body_exception(
    layout: Layout, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, data_dir = layout

    def fake_rmtree(path: Path, ignore_errors: bool = False) -> None:
        if not ignore_errors:
            raise PermissionError("read-only")

    monkeypatch.setattr("jforge.repository.template.impl.local.shutil.rmtree", fake_rmtree)
    with pytest.raises(ValueError, match="body"):
        with LocalTemplateRepository(LocalRepositoryMeta(path=source), data_dir):
            raise ValueError("body")


@pytest.mark.skipif(
    sys.platform != "win32", reason="read-only файлы блокируют rmtree только на Windows"
)
def test_refresh_survives_readonly_files_in_existing_cache(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "manifest.yml").write_text("meta:\n  name: t\n", encoding="utf-8")
    (source / "file.txt").write_text("x", encoding="utf-8")
    obj = source / ".git" / "objects" / "ab" / "cdef"
    obj.parent.mkdir(parents=True)
    obj.write_bytes(b"obj")
    os.chmod(obj, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
    meta = LocalRepositoryMeta(path=source)
    data_dir = tmp_path / "data"
    with LocalTemplateRepository(meta, data_dir):
        pass
    with LocalTemplateRepository(meta, data_dir) as template:
        assert (template.path / "file.txt").exists()
        assert not (template.path / ".git").exists()
