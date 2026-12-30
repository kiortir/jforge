"""Plugin runner behavior: consent resolution, lint gating, op execution.

Execution goes through a ``FakeRuntime`` double that drives the real
``worker.py`` in a host subprocess, so the whole host-worker protocol is
exercised without the wasm guest. The single end-to-end test at the
bottom uses the real wasmtime guest and skips when the vendored
``python.wasm`` asset is not prepared (mirroring
``tests/test_plugins/test_runtime.py``).
"""

import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import cast, override

import pytest

from jforge.config import TrustManager
from jforge.dto.template.manifest import TemplateVariable
from jforge.exceptions.manifest import InvalidManifestException
from jforge.exceptions.plugins import (
    PluginExecutionException,
    PluginLintException,
    PluginNetworkUnavailableException,
    PluginProtocolException,
    UntrustedPluginException,
)
from jforge.plugins import runner as runner_module
from jforge.plugins import vendor
from jforge.plugins import worker as worker_module
from jforge.plugins.hash import hash_plugin_files
from jforge.plugins.protocol import (
    OpRequest,
    OpResponse,
    decode_response,
    encode_request,
)
from jforge.plugins.runner import PluginRunner
from jforge.plugins.runtime import PluginRuntime
from jforge.template.types import TemplateValues

WORKER_PATH = Path(worker_module.__file__)

IDENTITY = "local|demo"

_VAR_SPECS = [
    TemplateVariable(name="app_name"),
    TemplateVariable(name="secret", kind="password"),
]

_NO_PLUGINS_MANIFEST = "\n".join(
    [
        "meta:",
        "  name: demo",
        "variables:",
        "  - name: app_name",
    ]
)

_HOOKS_MANIFEST = "\n".join(
    [
        "meta:",
        "  name: demo",
        "variables:",
        "  - name: app_name",
        "  - name: secret",
        "    kind: password",
        "plugins:",
        "  - path: plugins/hooks.py",
        "    entrypoints: [compute, before_render]",
    ]
)

_COMPUTE_ONLY_MANIFEST = "\n".join(
    [
        "meta:",
        "  name: demo",
        "variables:",
        "  - name: app_name",
        "  - name: secret",
        "    kind: password",
        "plugins:",
        "  - path: plugins/hooks.py",
        "    entrypoints: [compute]",
    ]
)

_NETWORK_MANIFEST = "\n".join(
    [
        "meta:",
        "  name: demo",
        "variables:",
        "  - name: app_name",
        "plugins:",
        "  - path: plugins/hooks.py",
        "    entrypoints: [compute]",
        "    capabilities: [network]",
    ]
)

_NETWORK_POST_MANIFEST = "\n".join(
    [
        "meta:",
        "  name: demo",
        "variables:",
        "  - name: app_name",
        "plugins:",
        "  - path: plugins/post.py",
        "    entrypoints: [after_generate]",
        "    capabilities: [network]",
    ]
)

_POST_MANIFEST = "\n".join(
    [
        "meta:",
        "  name: demo",
        "variables:",
        "  - name: app_name",
        "plugins:",
        "  - path: plugins/post.py",
        "    entrypoints: [after_generate]",
    ]
)

_FULL_MANIFEST = "\n".join(
    [
        "meta:",
        "  name: demo",
        "variables:",
        "  - name: app_name",
        "plugins:",
        "  - path: plugins/hooks.py",
        "    entrypoints: [compute, before_render, after_generate]",
    ]
)

_HOOKS_PLUGIN = "\n".join(
    [
        "def compute(values, scratch):",
        "    return {'seen': ','.join(sorted(values)), 'derived': 'v1'}",
        "",
        "",
        "def before_render(values, scratch):",
        "    return {'extra': 'b'}",
    ]
)

_FAILING_COMPUTE_PLUGIN = "\n".join(
    [
        "def compute(values, scratch):",
        "    raise RuntimeError('compute boom')",
    ]
)

_FAILING_POST_PLUGIN = "\n".join(
    [
        "def after_generate(dest, values, scratch):",
        "    raise RuntimeError('post boom')",
    ]
)

_OK_POST_PLUGIN = "\n".join(
    [
        "def after_generate(dest, values, scratch):",
        "    return None",
    ]
)

_FULL_PLUGIN = "\n".join(
    [
        "def compute(values, scratch):",
        "    return {'derived': 'v1'}",
        "",
        "",
        "def before_render(values, scratch):",
        "    return {}",
        "",
        "",
        "def after_generate(dest, values, scratch):",
        "    return None",
    ]
)

# Lint-clean and guest-safe: the real-wasm end-to-end plugin.
_GUEST_COMPUTE_PLUGIN = "\n".join(
    [
        "def compute(values, scratch):",
        "    return {'seen': ','.join(sorted(values))}",
    ]
)


class FakeRuntime(PluginRuntime):
    """``PluginRuntime`` double: the real worker in a host subprocess.

    The worker stays runtime-agnostic, so running it with ``sys.executable``
    validates the same protocol the wasm guest speaks without the guest
    asset.
    """

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[tuple[Path, OpRequest]] = []

    @override
    def run(
        self,
        plugin_path: Path,
        request: OpRequest,
        *,
        scratch: Path,
        allow_network: bool,
        timeout: float = 30.0,
    ) -> OpResponse:
        if allow_network:
            raise PluginNetworkUnavailableException("Сетевые операции в плагинах недоступны")
        self.calls.append((plugin_path, request))
        completed = subprocess.run(
            [sys.executable, str(WORKER_PATH), str(plugin_path), str(scratch)],
            input=encode_request(request),
            capture_output=True,
            encoding="utf-8",
            timeout=timeout,
        )
        lines = [line for line in completed.stdout.splitlines() if line.strip()]
        if not lines:
            raise PluginExecutionException(
                f"Воркер не вернул ответ; stderr: {completed.stderr.strip()}"
            )
        return decode_response(lines[-1])


class _ProtocolBrokenRuntime(PluginRuntime):
    """Runtime double whose guest never produces a protocol answer."""

    @override
    def run(
        self,
        plugin_path: Path,
        request: OpRequest,
        *,
        scratch: Path,
        allow_network: bool,
        timeout: float = 30.0,
    ) -> OpResponse:
        raise PluginProtocolException("Плагин не вернул ответ воркера")


class ConsentStub:
    """Test double for the cli ``ask_consent`` callable."""

    def __init__(self, decision: str) -> None:
        self.decision = decision
        self.calls: list[tuple[str, str, tuple[str, ...], tuple[str, ...]]] = []

    def __call__(
        self, template_name: str, identity: str, plugin_files: list[str], capabilities: list[str]
    ) -> str:
        self.calls.append((template_name, identity, tuple(plugin_files), tuple(capabilities)))
        return self.decision


def _make_template(tmp_path: Path, manifest_text: str, plugins: dict[str, str]) -> Path:
    tpl = tmp_path / "tpl"
    tpl.mkdir()
    (tpl / "manifest.yml").write_text(manifest_text, encoding="utf-8")
    for relative, source in plugins.items():
        plugin_path = tpl / relative
        plugin_path.parent.mkdir(parents=True, exist_ok=True)
        plugin_path.write_text(source, encoding="utf-8")
    return tpl


def _make_runner(
    tmp_path: Path, runtime: PluginRuntime, consent: Callable[..., str] | None = None
) -> PluginRunner:
    return PluginRunner(runtime, TrustManager(tmp_path / "data"), consent=consent)


def _pre(
    runner: PluginRunner,
    tpl: Path,
    values: TemplateValues,
    *,
    trust_flag: bool | None = None,
    interactive: bool = True,
) -> TemplateValues:
    return runner.run_pre_render(
        _VAR_SPECS,
        IDENTITY,
        "demo",
        tpl,
        values,
        trust_flag=trust_flag,
        interactive=interactive,
    )


def _post(
    runner: PluginRunner,
    tpl: Path,
    values: TemplateValues,
    dest: Path,
    *,
    trust_flag: bool | None = None,
    interactive: bool = True,
) -> None:
    return runner.run_post_render(
        _VAR_SPECS,
        IDENTITY,
        "demo",
        tpl,
        values,
        trust_flag=trust_flag,
        interactive=interactive,
        dest=dest,
    )


def _prepared_python_wasm() -> Path:
    """Skip the test when the vendored guest asset is not available."""
    if os.environ.get("JFORGE_SKIP_WASI") == "1":
        pytest.skip("python.wasm asset not prepared")
    try:
        return vendor.ensure_python_wasm()
    except PluginExecutionException:
        pytest.skip("python.wasm asset not prepared")


def test_no_plugins_noop(tmp_path: Path) -> None:
    tpl = _make_template(tmp_path, _NO_PLUGINS_MANIFEST, {})
    runtime = FakeRuntime()
    consent = ConsentStub("once")
    runner = _make_runner(tmp_path, runtime, consent)
    values: TemplateValues = {"app_name": "x"}

    result = _pre(runner, tpl, values)

    assert result is values
    assert runtime.calls == []
    assert consent.calls == []


def test_no_trust_flag_noop_without_plugins(tmp_path: Path) -> None:
    tpl = _make_template(tmp_path, _NO_PLUGINS_MANIFEST, {})
    runtime = FakeRuntime()
    consent = ConsentStub("once")
    runner = _make_runner(tmp_path, runtime, consent)
    values: TemplateValues = {"app_name": "x"}

    result = _pre(runner, tpl, values, trust_flag=False, interactive=False)

    # --no-trust is only meaningful when plugins are present: a plugin-less
    # template runs the zero-overhead path even with the flag set.
    assert result is values
    assert runtime.calls == []
    assert consent.calls == []


def test_missing_plugin_file_invalid_manifest(tmp_path: Path) -> None:
    # The manifest promises plugins/hooks.py but the file is absent.
    tpl = _make_template(tmp_path, _HOOKS_MANIFEST, {})
    runner = _make_runner(tmp_path, FakeRuntime())

    with pytest.raises(InvalidManifestException) as exc_info:
        _pre(runner, tpl, {"app_name": "x"})

    assert exc_info.value.manifest_path == tpl / "manifest.yml"
    assert "Файл плагина 'plugins/hooks.py' не найден" in str(exc_info.value)


def test_lint_failure_aborts_before_consent(tmp_path: Path) -> None:
    tpl = _make_template(tmp_path, _HOOKS_MANIFEST, {"plugins/hooks.py": "import os\n"})
    runtime = FakeRuntime()
    consent = ConsentStub("once")
    runner = _make_runner(tmp_path, runtime, consent)

    with pytest.raises(PluginLintException):
        _pre(runner, tpl, {"app_name": "x"})

    assert consent.calls == []
    assert runtime.calls == []


def test_trusted_silent_once(tmp_path: Path) -> None:
    tpl = _make_template(tmp_path, _HOOKS_MANIFEST, {"plugins/hooks.py": _HOOKS_PLUGIN})
    runtime = FakeRuntime()
    consent = ConsentStub("once")
    trust = TrustManager(tmp_path / "data")
    trust.remember(IDENTITY, hash_plugin_files(tpl, ["plugins/hooks.py"]))
    runner = PluginRunner(runtime, trust, consent=consent)

    result = _pre(runner, tpl, {"app_name": "x", "secret": "s"})

    assert consent.calls == []
    assert result["derived"] == "v1"
    assert len(runtime.calls) == 2


def test_non_tty_fail_closed(tmp_path: Path) -> None:
    tpl = _make_template(tmp_path, _HOOKS_MANIFEST, {"plugins/hooks.py": _HOOKS_PLUGIN})
    runtime = FakeRuntime()
    runner = _make_runner(tmp_path, runtime, consent=None)

    with pytest.raises(UntrustedPluginException) as exc_info:
        _pre(runner, tpl, {"app_name": "x"}, trust_flag=None, interactive=False)

    assert str(exc_info.value) == (
        "Шаблон содержит исполняемый код, но доверие не выдано: "
        "запустите в терминале или передайте --trust"
    )
    assert runtime.calls == []
    assert not (tmp_path / "data" / "trust.json").exists()


def test_non_tty_with_trust_flag_once(tmp_path: Path) -> None:
    tpl = _make_template(tmp_path, _HOOKS_MANIFEST, {"plugins/hooks.py": _HOOKS_PLUGIN})
    runtime = FakeRuntime()
    runner = _make_runner(tmp_path, runtime, consent=None)

    result = _pre(runner, tpl, {"app_name": "x"}, trust_flag=True, interactive=False)

    assert result["derived"] == "v1"
    assert len(runtime.calls) == 2
    # One-shot approval: nothing persisted to the trust store.
    assert not (tmp_path / "data" / "trust.json").exists()


def test_consent_remember_persists(tmp_path: Path) -> None:
    tpl = _make_template(tmp_path, _HOOKS_MANIFEST, {"plugins/hooks.py": _HOOKS_PLUGIN})
    runtime = FakeRuntime()
    consent = ConsentStub("remember")
    trust = TrustManager(tmp_path / "data")
    runner = PluginRunner(runtime, trust, consent=consent)

    result = _pre(runner, tpl, {"app_name": "x"})

    assert result["derived"] == "v1"
    assert consent.calls == [("demo", IDENTITY, ("plugins/hooks.py",), ())]
    plugin_hash = hash_plugin_files(tpl, ["plugins/hooks.py"])
    assert (tmp_path / "data" / "trust.json").exists()
    assert TrustManager(tmp_path / "data").is_trusted(IDENTITY, plugin_hash)


def test_consent_deny_raises(tmp_path: Path) -> None:
    tpl = _make_template(tmp_path, _HOOKS_MANIFEST, {"plugins/hooks.py": _HOOKS_PLUGIN})
    runtime = FakeRuntime()
    consent = ConsentStub("deny")
    runner = _make_runner(tmp_path, runtime, consent)

    with pytest.raises(UntrustedPluginException):
        _pre(runner, tpl, {"app_name": "x"})

    assert runtime.calls == []
    assert not (tmp_path / "data" / "trust.json").exists()


def test_hash_mismatch_reprompts(tmp_path: Path) -> None:
    tpl = _make_template(tmp_path, _HOOKS_MANIFEST, {"plugins/hooks.py": _HOOKS_PLUGIN})
    consent = ConsentStub("remember")
    trust = TrustManager(tmp_path / "data")
    first = PluginRunner(FakeRuntime(), trust, consent=consent)

    _pre(first, tpl, {"app_name": "x"})
    assert len(consent.calls) == 1

    # The plugin bytes change on the branch: remembered trust for the old
    # hash must not cover the new code.
    plugin_path = tpl / "plugins" / "hooks.py"
    plugin_path.write_text(_HOOKS_PLUGIN + "\n# touched\n", encoding="utf-8")

    second = PluginRunner(FakeRuntime(), trust, consent=consent)
    _pre(second, tpl, {"app_name": "x"})

    assert len(consent.calls) == 2
    hashes = {entry.plugin_hash for entry in trust.list_entries()}
    assert len(hashes) == 2


def test_compute_and_before_render_merge_results(tmp_path: Path) -> None:
    tpl = _make_template(tmp_path, _HOOKS_MANIFEST, {"plugins/hooks.py": _HOOKS_PLUGIN})
    runtime = FakeRuntime()
    runner = _make_runner(tmp_path, runtime, ConsentStub("once"))

    result = _pre(runner, tpl, {"app_name": "x", "secret": "s"})

    ops = [request.op for _, request in runtime.calls]
    assert ops == ["compute", "before_render"]
    assert result["seen"] == "app_name"
    assert result["derived"] == "v1"
    assert result["extra"] == "b"
    # Password value survives in values itself: only the payload hides it.
    assert result["secret"] == "s"
    # before_render sees the results merged by the compute phase.
    before_request = runtime.calls[1][1]
    assert before_request.payload["derived"] == "v1"
    assert before_request.name == "plugins/hooks.py"


def test_password_values_excluded_from_payload(tmp_path: Path) -> None:
    tpl = _make_template(tmp_path, _HOOKS_MANIFEST, {"plugins/hooks.py": _HOOKS_PLUGIN})
    runtime = FakeRuntime()
    runner = _make_runner(tmp_path, runtime, ConsentStub("once"))

    result = _pre(runner, tpl, {"app_name": "x", "secret": "hunter2"})

    compute_payload = runtime.calls[0][1].payload
    assert "secret" not in compute_payload
    assert compute_payload["app_name"] == "x"
    assert "secret" not in runtime.calls[1][1].payload
    assert result["seen"] == "app_name"


def test_post_render_noop_without_plugins(tmp_path: Path) -> None:
    tpl = _make_template(tmp_path, _NO_PLUGINS_MANIFEST, {})
    runtime = FakeRuntime()
    consent = ConsentStub("once")
    runner = _make_runner(tmp_path, runtime, consent)
    dest = tmp_path / "dest"

    assert _post(runner, tpl, {"app_name": "x"}, dest) is None
    assert runtime.calls == []
    assert consent.calls == []


def test_post_render_failure_raises_execution(tmp_path: Path) -> None:
    tpl = _make_template(tmp_path, _POST_MANIFEST, {"plugins/post.py": _FAILING_POST_PLUGIN})
    runtime = FakeRuntime()
    consent = ConsentStub("once")
    runner = _make_runner(tmp_path, runtime, consent)
    dest = tmp_path / "dest"
    dest.mkdir()
    keep = dest / "keep.txt"
    keep.write_text("project", encoding="utf-8")

    with pytest.raises(PluginExecutionException) as exc_info:
        _post(runner, tpl, {"app_name": "x"}, dest)

    assert "post boom" in str(exc_info.value)
    # The runner never touches the generated project.
    assert keep.read_text(encoding="utf-8") == "project"


def test_post_render_protocol_failure_raises_execution(tmp_path: Path) -> None:
    tpl = _make_template(tmp_path, _POST_MANIFEST, {"plugins/post.py": _OK_POST_PLUGIN})
    runner = _make_runner(tmp_path, _ProtocolBrokenRuntime(), ConsentStub("once"))

    with pytest.raises(PluginExecutionException) as exc_info:
        _post(runner, tpl, {"app_name": "x"}, tmp_path / "dest")

    # A guest that never answers the protocol is still an execution
    # failure at the post-hook seam, not a leaked protocol error.
    assert "Плагин не вернул ответ воркера" in str(exc_info.value)


def test_post_render_network_unavailable_raises_execution(tmp_path: Path) -> None:
    tpl = _make_template(tmp_path, _NETWORK_POST_MANIFEST, {"plugins/post.py": _OK_POST_PLUGIN})
    runner = _make_runner(tmp_path, FakeRuntime(), ConsentStub("once"))

    # The declared-but-unavailable network capability still honors the
    # post-failure contract at this seam: it surfaces as an execution
    # failure carrying the original network text, so the cli layer reports
    # that the project was created but the post-hook failed.
    with pytest.raises(PluginExecutionException) as exc_info:
        _post(runner, tpl, {"app_name": "x"}, tmp_path / "dest")

    assert "Сетевые операции в плагинах недоступны" in str(exc_info.value)


def test_consent_asked_once_across_pre_and_post(tmp_path: Path) -> None:
    tpl = _make_template(tmp_path, _FULL_MANIFEST, {"plugins/hooks.py": _FULL_PLUGIN})
    runtime = FakeRuntime()
    consent = ConsentStub("once")
    runner = _make_runner(tmp_path, runtime, consent)
    specs = [TemplateVariable(name="app_name")]

    runner.run_pre_render(
        specs,
        IDENTITY,
        "demo",
        tpl,
        {"app_name": "x"},
        trust_flag=None,
        interactive=True,
    )
    runner.run_post_render(
        specs,
        IDENTITY,
        "demo",
        tpl,
        {"app_name": "x"},
        trust_flag=None,
        interactive=True,
        dest=tmp_path / "dest",
    )

    assert len(consent.calls) == 1
    ops = [request.op for _, request in runtime.calls]
    assert ops == ["compute", "before_render", "after_generate"]
    post_payload = runtime.calls[-1][1].payload
    assert post_payload["dest"] == str(tmp_path / "dest")


def test_plugin_raising_in_compute_raises_execution(tmp_path: Path) -> None:
    tpl = _make_template(tmp_path, _HOOKS_MANIFEST, {"plugins/hooks.py": _FAILING_COMPUTE_PLUGIN})
    runtime = FakeRuntime()
    runner = _make_runner(tmp_path, runtime, ConsentStub("once"))

    with pytest.raises(PluginExecutionException) as exc_info:
        _pre(runner, tpl, {"app_name": "x"})

    # ok:false from the worker is the authoritative plugin-failure report.
    assert "compute boom" in str(exc_info.value)


def test_network_capability_flows_through_unchanged(tmp_path: Path) -> None:
    tpl = _make_template(tmp_path, _NETWORK_MANIFEST, {"plugins/hooks.py": _GUEST_COMPUTE_PLUGIN})
    runtime = FakeRuntime()
    runner = _make_runner(tmp_path, runtime, ConsentStub("once"))

    # The declared-but-unavailable v1 network capability must not be
    # remapped by the runner: the runtime's refusal surfaces as-is.
    with pytest.raises(PluginNetworkUnavailableException):
        _pre(runner, tpl, {"app_name": "x"})


def test_no_trust_flag_overrides_stored_trust(tmp_path: Path) -> None:
    tpl = _make_template(tmp_path, _HOOKS_MANIFEST, {"plugins/hooks.py": _HOOKS_PLUGIN})
    runtime = FakeRuntime()
    consent = ConsentStub("once")
    trust = TrustManager(tmp_path / "data")
    trust.remember(IDENTITY, hash_plugin_files(tpl, ["plugins/hooks.py"]))
    runner = PluginRunner(runtime, trust, consent=consent)

    # An explicit distrust flag outranks stored trust: --no-trust aborts.
    with pytest.raises(UntrustedPluginException) as exc_info:
        _pre(runner, tpl, {"app_name": "x"}, trust_flag=False, interactive=True)

    assert "--no-trust" in str(exc_info.value)
    assert consent.calls == []
    assert runtime.calls == []
    assert len(trust.list_entries()) == 1


def test_no_trust_flag_aborts_before_prompt(tmp_path: Path) -> None:
    tpl = _make_template(tmp_path, _HOOKS_MANIFEST, {"plugins/hooks.py": _HOOKS_PLUGIN})
    runtime = FakeRuntime()
    consent = ConsentStub("once")
    runner = _make_runner(tmp_path, runtime, consent)

    with pytest.raises(UntrustedPluginException):
        _pre(runner, tpl, {"app_name": "x"}, trust_flag=False, interactive=True)

    assert consent.calls == []
    assert runtime.calls == []
    assert not (tmp_path / "data" / "trust.json").exists()


def test_prompt_precedes_trust_flag(tmp_path: Path) -> None:
    tpl = _make_template(tmp_path, _HOOKS_MANIFEST, {"plugins/hooks.py": _HOOKS_PLUGIN})
    consent = ConsentStub("once")
    runner = _make_runner(tmp_path, FakeRuntime(), consent)

    _pre(runner, tpl, {"app_name": "x"}, trust_flag=True, interactive=True)

    # Resolution order: interactive consent is consulted before the flag;
    # "once" grants without persisting.
    assert len(consent.calls) == 1
    assert not (tmp_path / "data" / "trust.json").exists()


def test_pre_render_end_to_end_in_real_guest(tmp_path: Path) -> None:
    _prepared_python_wasm()
    tpl = _make_template(
        tmp_path, _COMPUTE_ONLY_MANIFEST, {"plugins/hooks.py": _GUEST_COMPUTE_PLUGIN}
    )
    trust = TrustManager(tmp_path / "data")
    trust.remember(IDENTITY, hash_plugin_files(tpl, ["plugins/hooks.py"]))
    runner = PluginRunner(PluginRuntime(), trust, consent=None)

    result = runner.run_pre_render(
        _VAR_SPECS,
        IDENTITY,
        "demo",
        tpl,
        {"app_name": "x", "secret": "s"},
        trust_flag=None,
        interactive=False,
    )

    assert result["seen"] == "app_name"


def test_public_payload_passes_list_values_through() -> None:
    specs = [
        TemplateVariable(name="required_services", kind="multiselect", options=["a"]),
        TemplateVariable(name="secret", kind="password"),
    ]
    values: TemplateValues = {"required_services": ["a"], "secret": "x"}
    public_payload = cast(
        Callable[[Sequence[TemplateVariable], TemplateValues], dict[str, str | list[str]]],
        getattr(runner_module, "_public_payload"),
    )
    assert public_payload(specs, values) == {"required_services": ["a"]}
