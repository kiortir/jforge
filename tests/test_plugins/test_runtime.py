"""End-to-end plugin execution inside the wasmtime guest.

These tests drive the real ``python.wasm`` guest, so each of them skips
when the vendored asset is not prepared locally or ``JFORGE_SKIP_WASI``
is set. ``test_missing_asset_message`` is the exception: it stubs the
cache directory itself and must always run. So does
``test_worker_named_plugin_rejected``: the reserved-name guard fires
before the guest asset is ever touched.
"""

import os
from pathlib import Path
from typing import cast

import pytest
from wasmtime import Engine, Module

from jforge.exceptions.plugins import (
    PluginExecutionException,
    PluginNetworkUnavailableException,
    PluginResourceLimitException,
)
from jforge.plugins import runtime as runtime_module
from jforge.plugins import vendor
from jforge.plugins.protocol import PROTOCOL_VERSION, OpRequest, OpResponse
from jforge.plugins.runtime import PluginRuntime

# The calibrated memory cap is module-private (reportPrivateUsage forbids
# direct attribute access in tests), so it is fetched by name and the cast
# restores its type for the plugin-source interpolation below.
_guest_memory_limit = cast("int", getattr(runtime_module, "_GUEST_MEMORY_LIMIT"))

COMPUTE_PLUGIN = "\n".join(
    [
        "def compute(values, scratch):",
        "    (scratch / 'seen.txt').write_text(values['marker'], encoding='utf-8')",
        "    return {'x': '1'}",
    ]
)

SLEEPING_PLUGIN = "\n".join(
    [
        "import time",
        "",
        "",
        "def compute(values, scratch):",
        "    time.sleep(600)",
    ]
)

CPU_LOOP_PLUGIN = "\n".join(
    [
        "def compute(values, scratch):",
        "    while True:",
        "        pass",
    ]
)

SOCKET_PLUGIN = "\n".join(
    [
        "import socket",
        "",
        "",
        "def compute(values, scratch):",
        "    socket.socket()",
        "    return {}",
    ]
)


def _prepared_python_wasm() -> Path:
    """Skip the test when the vendored guest asset is not available."""
    if os.environ.get("JFORGE_SKIP_WASI") == "1":
        pytest.skip("python.wasm asset not prepared")
    try:
        return vendor.ensure_python_wasm()
    except PluginExecutionException:
        pytest.skip("python.wasm asset not prepared")


@pytest.fixture
def runtime() -> PluginRuntime:
    return PluginRuntime()


@pytest.fixture
def plugin_path(tmp_path: Path) -> Path:
    path = tmp_path / "plugin.py"
    _ = path.write_text(COMPUTE_PLUGIN, encoding="utf-8")
    return path


@pytest.fixture
def request_() -> OpRequest:
    return OpRequest(
        protocol_version=PROTOCOL_VERSION,
        op="compute",
        name="vars",
        payload={"marker": "hello"},
    )


@pytest.fixture
def scratch_dir(tmp_path: Path) -> Path:
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    return scratch


def test_compute_op_roundtrip_in_guest(
    runtime: PluginRuntime, plugin_path: Path, request_: OpRequest, scratch_dir: Path
) -> None:
    _ = _prepared_python_wasm()

    response = runtime.run(plugin_path, request_, scratch=scratch_dir, allow_network=False)

    assert response == OpResponse(ok=True, result={"x": "1"})
    assert (scratch_dir / "seen.txt").read_text(encoding="utf-8") == "hello"


def test_timeout_raises(
    runtime: PluginRuntime, tmp_path: Path, request_: OpRequest, scratch_dir: Path
) -> None:
    """Both timeout mechanisms must raise the same Russian error.

    The CPU-loop guest is interrupted by the epoch deadline (typed
    ``TrapCode.INTERRUPT`` check) while the sleeping guest stays blocked
    in a WASI syscall and is abandoned by the watchdog thread.
    """
    _ = _prepared_python_wasm()
    cpu_loop = tmp_path / "cpu_loop.py"
    _ = cpu_loop.write_text(CPU_LOOP_PLUGIN, encoding="utf-8")
    sleeping = tmp_path / "sleeping.py"
    _ = sleeping.write_text(SLEEPING_PLUGIN, encoding="utf-8")

    for plugin in (cpu_loop, sleeping):
        with pytest.raises(PluginExecutionException) as excinfo:
            _ = runtime.run(plugin, request_, scratch=scratch_dir, allow_network=False, timeout=2.0)

        assert "2.0" in str(excinfo.value)


def test_network_denied_without_capability(
    runtime: PluginRuntime, tmp_path: Path, request_: OpRequest, scratch_dir: Path
) -> None:
    _ = _prepared_python_wasm()
    plugin = tmp_path / "socketed.py"
    _ = plugin.write_text(SOCKET_PLUGIN, encoding="utf-8")

    response = runtime.run(plugin, request_, scratch=scratch_dir, allow_network=False)

    assert response.ok is False
    assert response.result is None
    assert response.error is not None
    assert "58" in response.error


@pytest.mark.network
def test_network_allowed_with_capability(
    runtime: PluginRuntime, plugin_path: Path, request_: OpRequest, scratch_dir: Path
) -> None:
    _ = _prepared_python_wasm()

    with pytest.raises(PluginNetworkUnavailableException) as excinfo:
        _ = runtime.run(plugin_path, request_, scratch=scratch_dir, allow_network=True)

    assert "недоступн" in str(excinfo.value)


def test_missing_asset_message(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cache_dir = tmp_path / "cache"
    missing_url = (tmp_path / "missing.zip").as_uri()
    monkeypatch.setattr(vendor, "_cache_dir", lambda: cache_dir)
    monkeypatch.setattr(vendor, "WASM_ASSET_URL", missing_url)

    with pytest.raises(PluginExecutionException) as excinfo:
        _ = vendor.ensure_python_wasm()

    assert "python.wasm" in str(excinfo.value)
    assert str(missing_url) in str(excinfo.value)


def test_worker_named_plugin_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    plugin = tmp_path / "worker.py"
    _ = plugin.write_text("def compute(values, scratch):\n    return {}\n", encoding="utf-8")

    def fail_prepare() -> Path:
        raise AssertionError("asset preparation must not run for a rejected plugin name")

    monkeypatch.setattr(vendor, "ensure_python_wasm", fail_prepare)

    with pytest.raises(PluginExecutionException) as excinfo:
        _ = PluginRuntime().run(
            plugin,
            OpRequest(
                protocol_version=PROTOCOL_VERSION,
                op="compute",
                name="vars",
                payload={},
            ),
            scratch=tmp_path / "scratch",
            allow_network=False,
        )

    assert "worker.py" in str(excinfo.value)


def test_fuel_exhaustion_raises_resource_limit(
    runtime: PluginRuntime,
    tmp_path: Path,
    request_: OpRequest,
    scratch_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A budget far below guest startup must trip the fuel trap, not the timeout."""
    _ = _prepared_python_wasm()
    cpu_loop = tmp_path / "cpu_loop.py"
    _ = cpu_loop.write_text(CPU_LOOP_PLUGIN, encoding="utf-8")
    monkeypatch.setattr(runtime_module, "_GUEST_FUEL_BUDGET", 10**6)

    with pytest.raises(PluginResourceLimitException) as excinfo:
        _ = runtime.run(cpu_loop, request_, scratch=scratch_dir, allow_network=False)

    assert "квот" in str(excinfo.value)
    assert "был прерван" not in str(excinfo.value)


def test_memory_breach_does_not_succeed(
    runtime: PluginRuntime, tmp_path: Path, request_: OpRequest, scratch_dir: Path
) -> None:
    """Blowing the memory cap must fail: MemoryError answers ok:false through
    the worker, a malloc crash maps to the ordinary PluginExecutionException
    path. Success or a hang would be the bug (no typed memory event exists)."""
    _ = _prepared_python_wasm()
    hog = tmp_path / "hog.py"
    _ = hog.write_text(
        "def compute(values, scratch):\n"
        + f"    bytearray({_guest_memory_limit})\n"
        + "    return {}\n",
        encoding="utf-8",
    )

    try:
        response = runtime.run(hog, request_, scratch=scratch_dir, allow_network=False)
    except PluginExecutionException:
        return
    assert response.ok is False


def test_engine_and_module_reused_across_ops(
    runtime: PluginRuntime,
    plugin_path: Path,
    request_: OpRequest,
    scratch_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _prepared_python_wasm()
    compiles: list[Engine] = []
    real = runtime_module.aot.load_or_compile

    def counting(engine: Engine, path: Path) -> Module:
        compiles.append(engine)
        return real(engine, path)

    monkeypatch.setattr(runtime_module.aot, "load_or_compile", counting)

    runtime.run(plugin_path, request_, scratch=scratch_dir, allow_network=False)
    runtime.run(plugin_path, request_, scratch=scratch_dir, allow_network=False)

    assert len(compiles) == 1


def test_stale_cache_discarded_when_asset_changes(
    runtime: PluginRuntime,
    plugin_path: Path,
    request_: OpRequest,
    scratch_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _prepared_python_wasm()
    compiles: list[Engine] = []
    real = runtime_module.aot.load_or_compile

    def counting(engine: Engine, path: Path) -> Module:
        compiles.append(engine)
        return real(engine, path)

    monkeypatch.setattr(runtime_module.aot, "load_or_compile", counting)

    python_wasm = vendor.ensure_python_wasm()
    # The asset mtime is shared user-cache state, so pin a deterministic
    # baseline first: a prior run of this test may have left it at 1e9.
    os.utime(python_wasm, ns=(2_000_000_000, 2_000_000_000))
    runtime.run(plugin_path, request_, scratch=scratch_dir, allow_network=False)
    os.utime(python_wasm, ns=(1_000_000_000, 1_000_000_000))
    runtime.run(plugin_path, request_, scratch=scratch_dir, allow_network=False)

    assert len(compiles) == 2
