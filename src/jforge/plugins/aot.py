"""Fail-open on-disk AOT cache of the compiled plugin guest module."""

import hashlib
import importlib.metadata
import os
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import cast

from wasmtime import Engine, Module

from jforge.logger import logger
from jforge.plugins import vendor

# The vendored-asset cache root is module-private (reportPrivateUsage forbids
# direct attribute access), so it is fetched by name and the cast restores its
# real signature. The lookup happens at call time (inside _aot_dir), which is
# what keeps vendor._cache_dir monkeypatchable.
_AOT_DIR_NAME = "aot"
_BIN_SUFFIX = ".bin"
_HASH_CHUNK_SIZE = 1 << 20


def _wasmtime_version() -> str:
    """Return the installed wasmtime version (artifact files are engine-bound)."""
    return importlib.metadata.version("wasmtime")


def _guest_sha256(python_wasm: Path) -> str:
    """Return the sha256 of the guest wasm bytes, streamed in chunks."""
    digest = hashlib.sha256()
    with python_wasm.open("rb") as stream:
        while chunk := stream.read(_HASH_CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def _aot_dir() -> Path:
    """Return the AOT cache directory inside the vendored guest cache."""
    cache_dir = cast("Callable[[], Path]", getattr(vendor, "_cache_dir"))()
    return cache_dir / _AOT_DIR_NAME


def _aot_path(python_wasm: Path) -> Path:
    """Return the artifact path keyed by guest bytes and wasmtime version."""
    return _aot_dir() / f"{_guest_sha256(python_wasm)}.{_wasmtime_version()}{_BIN_SUFFIX}"


def _cache_key(python_wasm: Path) -> Path | None:
    """Best-effort artifact path; ``None`` when the key cannot be computed."""
    try:
        return _aot_path(python_wasm)
    except Exception as error:  # noqa: BLE001 - key computation is best-effort
        logger.debug("Не удалось вычислить ключ AOT-кэша {}: {}", python_wasm, error)
        return None


def load_or_compile(engine: Engine, python_wasm: Path) -> Module:
    """Return the guest module, reusing the on-disk AOT artifact when it matches."""
    path = _cache_key(python_wasm)
    if path is not None and path.is_file():
        try:
            return Module.deserialize(engine, path.read_bytes())
        except Exception as error:  # noqa: BLE001 - any artifact problem is a cache miss
            logger.debug("AOT-кэш непригоден, перекомпиляция {}: {}", path, error)
    module = Module.from_file(engine, str(python_wasm))  # pyright: ignore[reportUnknownMemberType] - wasmtime stubs leave from_file partially unknown
    if path is not None:
        _save(module, path)
    return module


def _save(module: Module, path: Path) -> None:
    """Best-effort atomic artifact write; a broken cache never breaks a run.

    ``vendor._remove_stale`` wipes the whole cache dir (including ``aot/``)
    when the guest asset is refreshed; the sha256 key would keep us correct
    even if it did not.
    """
    temp_path: Path | None = None
    try:
        data = module.serialize()
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, suffix=".tmp") as stream:
            temp_path = Path(stream.name)
            _ = stream.write(data)
        os.replace(temp_path, path)
        temp_path = None
    except Exception as error:  # noqa: BLE001 - any cache write problem is skipped
        logger.debug("Не удалось сохранить AOT-артефакт {}: {}", path, error)
    finally:
        if temp_path is not None:
            _ = temp_path.unlink(missing_ok=True)
