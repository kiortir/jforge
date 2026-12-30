"""On-disk AOT cache of the compiled plugin guest module."""

import importlib.metadata
from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest
from wasmtime import Config, Engine, Module, WasmtimeError

from jforge.plugins import aot, vendor

# The AOT artifact path/version helpers are module-private (reportPrivateUsage
# forbids direct attribute access in tests), so they are fetched by name and
# the casts restore their real signatures for the call sites below.
_aot_path = cast("Callable[[Path], Path]", getattr(aot, "_aot_path"))
_wasmtime_version = cast("Callable[[], str]", getattr(aot, "_wasmtime_version"))

MINIMAL_WASM = b"\x00asm\x01\x00\x00\x00"


@pytest.fixture
def python_wasm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(vendor, "_cache_dir", lambda: tmp_path / "cache")
    path = tmp_path / "python.wasm"
    _ = path.write_bytes(MINIMAL_WASM)
    return path


@pytest.fixture
def engine() -> Engine:
    return Engine(Config())


def test_load_or_compile_writes_cache(python_wasm: Path, engine: Engine) -> None:
    module = aot.load_or_compile(engine, python_wasm)

    assert isinstance(module, Module)
    assert _aot_path(python_wasm).is_file()


def test_second_load_serves_from_cache(
    python_wasm: Path, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ = aot.load_or_compile(engine, python_wasm)

    def fail_compile(*_args: object, **_kwargs: object) -> Module:
        raise AssertionError("cache hit must not recompile from python.wasm")

    monkeypatch.setattr(Module, "from_file", fail_compile)
    module = aot.load_or_compile(Engine(Config()), python_wasm)
    assert isinstance(module, Module)


def test_corrupted_cache_falls_back(python_wasm: Path, engine: Engine) -> None:
    _ = aot.load_or_compile(engine, python_wasm)
    _ = _aot_path(python_wasm).write_bytes(b"garbage")

    module = aot.load_or_compile(engine, python_wasm)

    assert isinstance(module, Module)
    assert _aot_path(python_wasm).read_bytes() != b"garbage"


def test_aot_path_keys_guest_bytes_and_version(python_wasm: Path) -> None:
    first = _aot_path(python_wasm)
    _ = python_wasm.write_bytes(MINIMAL_WASM + b"\x00")

    second = _aot_path(python_wasm)

    assert first != second
    assert _wasmtime_version() in first.name


def test_version_lookup_failure_falls_back_to_compile(
    python_wasm: Path, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    def raise_not_found() -> str:
        raise importlib.metadata.PackageNotFoundError("wasmtime")

    monkeypatch.setattr(aot, "_wasmtime_version", raise_not_found)

    module = aot.load_or_compile(engine, python_wasm)

    assert isinstance(module, Module)


def test_serialize_failure_is_skipped(
    python_wasm: Path, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_serialize(_self: Module) -> bytes:
        raise WasmtimeError("serialize exploded")

    monkeypatch.setattr(Module, "serialize", fail_serialize)

    module = aot.load_or_compile(engine, python_wasm)

    assert isinstance(module, Module)
    artifact_dir = python_wasm.parent / "cache" / "aot"
    leftovers = [entry.name for entry in artifact_dir.glob("*.tmp")]
    assert leftovers == []


def test_cache_dir_resolved_per_call(python_wasm: Path, engine: Engine) -> None:
    module = aot.load_or_compile(engine, python_wasm)

    assert isinstance(module, Module)
    artifact_dir = python_wasm.parent / "cache" / "aot"
    artifacts = list(artifact_dir.glob(f"*.{_wasmtime_version()}.bin"))
    assert artifacts != []
