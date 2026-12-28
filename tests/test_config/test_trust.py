from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from jforge.config import TrustManager
from jforge.dto.config import TrustEntry
from jforge.plugins.hash import hash_plugin_files


@pytest.fixture
def data_dir() -> Iterator[Path]:
    with TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


def test_roundtrip_persist(data_dir: Path) -> None:
    manager = TrustManager(data_dir)
    assert not (data_dir / "trust.json").exists()
    assert not manager.is_trusted("git|https://example.com|main", "a" * 64)

    manager.remember("git|https://example.com|main", "a" * 64)

    assert (data_dir / "trust.json").exists()
    fresh = TrustManager(data_dir)
    assert fresh.is_trusted("git|https://example.com|main", "a" * 64)


def test_store_file_is_utf8_encoded(data_dir: Path) -> None:
    identity = "git|https://пример.тест|main"
    manager = TrustManager(data_dir)
    manager.remember(identity, "a" * 64)

    # On non-UTF-8 locales (e.g. cp1251) an unencoded write_text produces
    # bytes that must not silently depend on the machine locale.
    raw = (data_dir / "trust.json").read_bytes().decode("utf-8")
    assert identity in raw

    fresh = TrustManager(data_dir)
    assert fresh.is_trusted(identity, "a" * 64)


def test_hash_mismatch_not_trusted(data_dir: Path) -> None:
    manager = TrustManager(data_dir)
    manager.remember("git|https://example.com|main", "a" * 64)

    fresh = TrustManager(data_dir)
    assert fresh.is_trusted("git|https://example.com|main", "a" * 64)
    assert not fresh.is_trusted("git|https://example.com|main", "b" * 64)


def test_identity_mismatch_not_trusted(data_dir: Path) -> None:
    manager = TrustManager(data_dir)
    manager.remember("git|https://example.com|main", "a" * 64)

    fresh = TrustManager(data_dir)
    assert not fresh.is_trusted("git|https://example.com|dev", "a" * 64)


def test_revoke_removes_all_and_counts(data_dir: Path) -> None:
    manager = TrustManager(data_dir)
    manager.remember("git|https://example.com|main", "a" * 64)
    manager.remember("git|https://example.com|main", "b" * 64)
    manager.remember("local|C:\\tpl", "a" * 64)

    removed = manager.revoke("git|https://example.com|main")

    assert removed == 2
    remaining = manager.list_entries()
    assert len(remaining) == 1
    assert remaining[0].identity == "local|C:\\tpl"
    assert manager.revoke("git|https://example.com|main") == 0


def test_hash_stable_and_content_sensitive(data_dir: Path) -> None:
    plugins = data_dir / "plugins"
    plugins.mkdir()
    (plugins / "compute.py").write_text("def compute(v):\n    return v\n", encoding="utf-8")
    (plugins / "helpers.py").write_text("X = 1\n", encoding="utf-8")

    first = hash_plugin_files(data_dir, ["plugins/compute.py", "plugins/helpers.py"])
    reordered = hash_plugin_files(data_dir, ["plugins/helpers.py", "plugins/compute.py"])

    assert first == reordered
    assert len(first) == 64

    (plugins / "helpers.py").write_text("X = 2\n", encoding="utf-8")
    changed = hash_plugin_files(data_dir, ["plugins/compute.py", "plugins/helpers.py"])

    assert changed != first


def test_store_returns_copy(data_dir: Path) -> None:
    manager = TrustManager(data_dir)
    manager.remember("git|https://example.com|main", "a" * 64)

    store = manager.store
    store.entries.append(
        TrustEntry(identity="intruder", plugin_hash="c" * 64, created_at=datetime.now())
    )
    store.entries[0].plugin_hash = "d" * 64

    assert manager.store.entries == manager.list_entries()
    assert len(manager.list_entries()) == 1
    assert manager.list_entries()[0].plugin_hash == "a" * 64
    assert not manager.is_trusted("intruder", "c" * 64)

    entries = manager.list_entries()
    entries[0].plugin_hash = "e" * 64
    entries.append(TrustEntry(identity="intruder", plugin_hash="c" * 64, created_at=datetime.now()))

    assert manager.list_entries() == manager.store.entries
    assert len(manager.list_entries()) == 1
    assert manager.list_entries()[0].plugin_hash == "a" * 64
    assert manager.is_trusted("git|https://example.com|main", "a" * 64)
    assert not manager.is_trusted("git|https://example.com|main", "e" * 64)

    fresh = TrustManager(data_dir)
    assert fresh.list_entries() == manager.list_entries()
