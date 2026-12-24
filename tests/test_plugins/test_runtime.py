"""End-to-end plugin execution inside the wasmtime guest.

These tests drive the real ``python.wasm`` guest, so each of them skips
when the vendored asset is not prepared locally or ``JFORGE_SKIP_WASI``
is set. ``test_missing_asset_message`` is the exception: it stubs the
cache directory itself and must always run. So does
``test_worker_named_plugin_rejected``: the reserved-name guard fires
before the guest asset is ever touched.
"""

import os
import socket
from pathlib import Path

import pytest

from jforge.exceptions.plugins import (
    PluginExecutionException,
    PluginNetworkUnavailableException,
)
from jforge.plugins import vendor
from jforge.plugins.protocol import PROTOCOL_VERSION, OpRequest, OpResponse
from jforge.plugins.runtime import PluginRuntime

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
def runtime():
    return PluginRuntime()


@pytest.fixture
def plugin_path(tmp_path: Path):
    path = tmp_path / "plugin.py"
    path.write_text(COMPUTE_PLUGIN, encoding="utf-8")
    return path


@pytest.fixture
def request_():
    return OpRequest(
        protocol_version=PROTOCOL_VERSION,
        op="compute",
        name="vars",
        payload={"marker": "hello"},
    )


@pytest.fixture
def scratch_dir(tmp_path: Path):
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    return scratch


@pytest.fixture
def loopback_endpoint():
    """A reachable loopback listener a plugin could connect to."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    try:
        yield listener.getsockname()
    finally:
        listener.close()


def test_compute_op_roundtrip_in_guest(
    runtime, plugin_path, request_, scratch_dir
):
    _prepared_python_wasm()

    response = runtime.run(
        plugin_path, request_, scratch=scratch_dir, allow_network=False
    )

    assert response == OpResponse(ok=True, result={"x": "1"})
    assert (
        scratch_dir / "seen.txt"
    ).read_text(encoding="utf-8") == "hello"


def test_timeout_raises(runtime, tmp_path, request_, scratch_dir):
    """Both timeout mechanisms must raise the same Russian error.

    The CPU-loop guest is interrupted by the epoch deadline (typed
    ``TrapCode.INTERRUPT`` check) while the sleeping guest stays blocked
    in a WASI syscall and is abandoned by the watchdog thread.
    """
    _prepared_python_wasm()
    cpu_loop = tmp_path / "cpu_loop.py"
    cpu_loop.write_text(CPU_LOOP_PLUGIN, encoding="utf-8")
    sleeping = tmp_path / "sleeping.py"
    sleeping.write_text(SLEEPING_PLUGIN, encoding="utf-8")

    for plugin in (cpu_loop, sleeping):
        with pytest.raises(PluginExecutionException) as excinfo:
            runtime.run(
                plugin, request_, scratch=scratch_dir, allow_network=False, timeout=2.0
            )

        assert "2.0" in str(excinfo.value)


def test_network_denied_without_capability(
    runtime, tmp_path, request_, scratch_dir
):
    _prepared_python_wasm()
    plugin = tmp_path / "socketed.py"
    plugin.write_text(SOCKET_PLUGIN, encoding="utf-8")

    response = runtime.run(
        plugin, request_, scratch=scratch_dir, allow_network=False
    )

    assert response.ok is False
    assert response.result is None
    assert response.error is not None
    assert "58" in response.error


@pytest.mark.network
def test_network_allowed_with_capability(
    runtime, plugin_path, request_, scratch_dir, loopback_endpoint
):
    _prepared_python_wasm()

    with pytest.raises(PluginNetworkUnavailableException) as excinfo:
        runtime.run(
            plugin_path, request_, scratch=scratch_dir, allow_network=True
        )

    assert "недоступн" in str(excinfo.value)


def test_missing_asset_message(tmp_path, monkeypatch):
    cache_dir = tmp_path / "cache"
    missing_url = (tmp_path / "missing.zip").as_uri()
    monkeypatch.setattr(vendor, "_cache_dir", lambda: cache_dir)
    monkeypatch.setattr(vendor, "WASM_ASSET_URL", missing_url)

    with pytest.raises(PluginExecutionException) as excinfo:
        vendor.ensure_python_wasm()

    assert "python.wasm" in str(excinfo.value)
    assert str(missing_url) in str(excinfo.value)


def test_worker_named_plugin_rejected(tmp_path, monkeypatch):
    plugin = tmp_path / "worker.py"
    plugin.write_text("def compute(values, scratch):\n    return {}\n", encoding="utf-8")

    def fail_prepare() -> Path:
        raise AssertionError("asset preparation must not run for a rejected plugin name")

    monkeypatch.setattr(vendor, "ensure_python_wasm", fail_prepare)

    with pytest.raises(PluginExecutionException) as excinfo:
        PluginRuntime().run(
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
