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
# real signature. Attribute lookup at call time keeps it monkeypatchable.
_cache_dir = cast("Callable[[], Path]", getattr(vendor, "_cache_dir"))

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
    return _cache_dir() / _AOT_DIR_NAME


def _aot_path(python_wasm: Path) -> Path:
    """Return the artifact path keyed by guest bytes and wasmtime version."""
    return _aot_dir() / f"{_guest_sha256(python_wasm)}.{_wasmtime_version()}{_BIN_SUFFIX}"


def load_or_compile(engine: Engine, python_wasm: Path) -> Module:
    """Return the guest module, reusing the on-disk AOT artifact when it matches."""
    path = _aot_path(python_wasm)
    if path.is_file():
        try:
            return Module.deserialize(engine, path.read_bytes())
        except Exception as error:  # noqa: BLE001 - any artifact problem is a cache miss
            logger.debug("AOT-кэш непригоден, перекомпиляция {}: {}", path, error)
    module = Module.from_file(engine, str(python_wasm))  # pyright: ignore[reportUnknownMemberType] - wasmtime stubs leave from_file partially unknown
    _save(module, python_wasm)
    return module


def _save(module: Module, python_wasm: Path) -> None:
    """Best-effort atomic artifact write; a broken cache never breaks a run.

    ``vendor._remove_stale`` wipes the whole cache dir (including ``aot/``)
    when the guest asset is refreshed; the sha256 key would keep us correct
    even if it did not.
    """
    try:
        aot_dir = _aot_dir()
        aot_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=aot_dir, delete=False, suffix=".tmp") as stream:
            _ = stream.write(module.serialize())
            temp_path = Path(stream.name)
        os.replace(temp_path, _aot_path(python_wasm))
    except OSError as error:
        logger.debug("Не удалось сохранить AOT-артефакт {}: {}", python_wasm, error)
