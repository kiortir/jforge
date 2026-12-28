import errno
import os
import stat
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import pytest

from jforge.repository.template.impl.git_ import marker_path, write_marker
from jforge.service.cache import CacheEntry, CacheManager, git_cache_id, split_url_branch


def test_split_url_without_branch() -> None:
    assert split_url_branch("https://host/repo.git") == ("https://host/repo.git", None)


def test_split_url_with_branch() -> None:
    assert split_url_branch("https://host/repo.git#dev") == ("https://host/repo.git", "dev")


def test_split_scp_like_with_branch() -> None:
    assert split_url_branch("git@host:user/repo.git#feature/x") == (
        "git@host:user/repo.git",
        "feature/x",
    )


def test_split_branch_with_slash() -> None:
    assert split_url_branch("https://host/repo.git#feature/x") == (
        "https://host/repo.git",
        "feature/x",
    )


def test_split_empty_branch_raises() -> None:
    with pytest.raises(ValueError):
        _ = split_url_branch("https://host/repo.git#")


def test_git_cache_id_is_uuid5_of_identity() -> None:
    url = "https://host/repo.git"
    assert git_cache_id(url) == uuid5(NAMESPACE_URL, url)
    assert git_cache_id(url, "dev") == uuid5(NAMESPACE_URL, f"{url}#dev")


def test_git_cache_id_branch_varies() -> None:
    assert git_cache_id("https://host/r.git") != git_cache_id("https://host/r.git", "dev")


def _make_entry(data_dir: Path, url: str, branch: str | None, size: int = 0) -> Path:
    """Seed a fake cache entry (marker + optional junk file) without git."""
    path = data_dir / "git" / str(git_cache_id(url, branch))
    path.mkdir(parents=True)
    write_marker(path, url, branch)
    if size:
        _ = (path / "junk.bin").write_bytes(b"x" * size)
    return path


def test_list_entries_empty(tmp_path: Path) -> None:
    manager = CacheManager(tmp_path / "data")

    assert manager.list_entries() == ()


def test_list_entries_reports_url_branch_and_size(tmp_path: Path) -> None:
    url = "https://example.com/repo.git"
    entry = _make_entry(tmp_path / "data", url, "dev")
    _ = (entry / "a.bin").write_bytes(b"x" * 1024)
    nested = entry / "objects" / "ab"
    nested.mkdir(parents=True)
    _ = (nested / "cd").write_bytes(b"y" * 10)

    entries = CacheManager(tmp_path / "data").list_entries()

    # The marker file is part of the entry, so it is summed in as well.
    marker_size = marker_path(entry).stat().st_size
    assert entries == (
        CacheEntry(
            id=git_cache_id(url, "dev"),
            url=url,
            branch="dev",
            size_bytes=1024 + 10 + marker_size,
        ),
    )


def test_list_markerless_entry_shows_dash(tmp_path: Path) -> None:
    url = "https://example.com/orphan.git"
    entry = tmp_path / "data" / "git" / str(git_cache_id(url))
    entry.mkdir(parents=True)
    _ = (entry / "junk.bin").write_bytes(b"junk")

    entries = CacheManager(tmp_path / "data").list_entries()

    assert len(entries) == 1
    assert entries[0].id == git_cache_id(url)
    assert entries[0].url is None  # the CLI renders this column as '-'
    assert entries[0].branch is None


def test_list_entries_ignores_junk_directory(tmp_path: Path) -> None:
    url = "https://example.com/repo.git"
    _ = _make_entry(tmp_path / "data", url, None)
    junk = tmp_path / "data" / "git" / "not-a-uuid"
    junk.mkdir()
    _ = (junk / "junk.bin").write_bytes(b"junk")

    entries = CacheManager(tmp_path / "data").list_entries()

    assert len(entries) == 1
    assert entries[0].id == git_cache_id(url)
    assert junk.exists()  # listing never deletes anything


def test_list_entries_survives_file_vanishing_mid_scan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A file vanishing between is_file() and stat() is skipped, not a crash.

    Deterministic: ``Path.stat`` is patched to raise ``FileNotFoundError`` for
    one file only when called as ``item.stat()`` (default ``follow_symlinks``),
    while ``is_file()``'s internal ``stat(follow_symlinks=False)`` still sees a
    regular file — so the vanishing happens exactly at the guarded call.
    """
    url = "https://example.com/repo.git"
    entry = _make_entry(tmp_path / "data", url, None)
    _ = (entry / "keep.bin").write_bytes(b"x" * 5)
    ghost = entry / "ghost.bin"
    _ = ghost.write_bytes(b"y" * 7)

    real_stat = Path.stat

    def flaky_stat(path: Path, *, follow_symlinks: bool = True) -> os.stat_result:
        if path.name == "ghost.bin" and follow_symlinks:
            raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), str(path))
        return real_stat(path, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(Path, "stat", flaky_stat)

    entries = CacheManager(tmp_path / "data").list_entries()

    assert len(entries) == 1
    assert entries[0].id == git_cache_id(url)
    # Partial size: keep.bin plus the marker; ghost.bin is skipped by the guard.
    assert entries[0].size_bytes == 5 + marker_path(entry).stat().st_size


def test_clean_all_removes_everything_and_returns_count(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    _ = _make_entry(data_dir, "https://example.com/a.git", None)
    _ = _make_entry(data_dir, "https://example.com/b.git", "dev")

    assert CacheManager(data_dir).clean_all() == 2

    assert not (data_dir / "git").exists()


def test_clean_all_removes_junk_only_namespace_and_returns_zero(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    junk = data_dir / "git" / "not-a-uuid"
    junk.mkdir(parents=True)
    _ = (junk / "junk.bin").write_bytes(b"junk")

    assert CacheManager(data_dir).clean_all() == 0  # junk is not an entry

    assert not junk.exists()
    assert not (data_dir / "git").exists()  # "Кэш очищен" leaves no junk behind


def test_clean_all_without_namespace_returns_zero(tmp_path: Path) -> None:
    manager = CacheManager(tmp_path / "data")

    assert manager.clean_all() == 0
    assert not (tmp_path / "data" / "git").exists()


def test_clean_all_removes_readonly_files(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    entry = _make_entry(data_dir, "https://example.com/ro.git", None)
    obj = entry / ".git" / "objects" / "ab" / "cdef"
    obj.parent.mkdir(parents=True)
    _ = obj.write_bytes(b"obj")
    os.chmod(obj, 0o444)
    try:
        assert CacheManager(data_dir).clean_all() == 1

        assert not (data_dir / "git").exists()
    finally:
        # Restore writability so tmp_path cleanup cannot fail on Windows.
        if obj.exists():
            os.chmod(obj, stat.S_IWRITE)


def test_clean_one_by_id(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    url = "https://example.com/repo.git"
    entry = _make_entry(data_dir, url, None)
    other = _make_entry(data_dir, "https://example.com/other.git", None)

    assert CacheManager(data_dir).clean_one(str(git_cache_id(url))) == 1

    assert not entry.exists()
    assert other.exists()


def test_clean_one_by_url_branch(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    url = "https://example.com/repo.git"
    dev = _make_entry(data_dir, url, "dev")
    main = _make_entry(data_dir, url, "main")

    assert CacheManager(data_dir).clean_one(f"{url}#dev") == 1

    assert not dev.exists()
    assert main.exists()


def test_clean_one_bare_url_cascades_default_and_branches(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    url = "https://example.com/repo.git"
    default = _make_entry(data_dir, url, None)
    dev = _make_entry(data_dir, url, "dev")
    main = _make_entry(data_dir, url, "main")
    unrelated = _make_entry(data_dir, "https://example.com/unrelated.git", None)

    assert CacheManager(data_dir).clean_one(url) == 3

    assert not default.exists()
    assert not dev.exists()
    assert not main.exists()
    assert unrelated.exists()


def test_clean_one_bare_url_cascade_spares_unrelated_markerless_entry(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    url = "https://example.com/repo.git"
    default = _make_entry(data_dir, url, None)
    # A markerless entry whose dir name is not uuid5(url): no marker match,
    # no name match — the cascade must leave it alone.
    markerless = data_dir / "git" / str(git_cache_id("https://example.com/orphan.git"))
    markerless.mkdir(parents=True)
    _ = (markerless / "junk.bin").write_bytes(b"junk")

    assert CacheManager(data_dir).clean_one(url) == 1

    assert not default.exists()  # branchless entry removed via the name match
    assert markerless.exists()


def test_clean_one_by_id_removes_markerless_entry(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    url = "https://example.com/orphan.git"
    entry = data_dir / "git" / str(git_cache_id(url))
    entry.mkdir(parents=True)
    _ = (entry / "junk.bin").write_bytes(b"junk")

    assert CacheManager(data_dir).clean_one(str(git_cache_id(url))) == 1

    assert not entry.exists()


def test_clean_one_unknown_key_returns_zero(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    kept = _make_entry(data_dir, "https://example.com/kept.git", None)
    manager = CacheManager(data_dir)

    assert manager.clean_one("https://example.com/missing.git") == 0
    assert manager.clean_one("nope") == 0
    # An empty '#' fragment is an unknown key, not an error path.
    assert manager.clean_one("https://example.com/kept.git#") == 0

    assert kept.exists()
