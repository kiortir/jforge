"""Consent-gated execution of template plugin entrypoints.

The runner owns the whole trust decision so no cli imports happen below
the cli layer. Resolution order: an explicit ``--no-trust`` aborts
whenever plugins are present; a stored trust decision is honoured
silently; interactive sessions are asked for consent (``remember``
persists, ``once`` proceeds, ``deny`` aborts); the ``--trust`` flag
grants a one-shot approval; everything else fails closed with
:class:`UntrustedPluginException`. Plugin code itself runs
in the sandboxed :class:`~jforge.plugins.runtime.PluginRuntime` guest;
this module only vets plugin files (lint), keys trust by content hash,
strips password-kind values from payloads and maps protocol outcomes
onto domain exceptions.
"""

import shutil
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from jforge.config.trust import TrustManager
from jforge.dto.template.manifest import PluginSpec, TemplateVariable
from jforge.exceptions.manifest import InvalidManifestException
from jforge.exceptions.plugins import (
    PluginExecutionException,
    PluginNetworkUnavailableException,
    PluginProtocolException,
    UntrustedPluginException,
)
from jforge.plugins.hash import hash_plugin_files
from jforge.plugins.lint import lint_plugin
from jforge.plugins.protocol import PROTOCOL_VERSION, OpRequest, OpResponse
from jforge.plugins.runtime import PluginRuntime
from jforge.template.template import MANIFEST_NAMES, ProjectTemplate
from jforge.template.types import TemplateValues

_PRE_RENDER_OPS: tuple[str, ...] = ("compute", "before_render")

_POST_RENDER_OP = "after_generate"

_PASSWORD_KIND = "password"

_FAIL_CLOSED_MESSAGE = (
    "Шаблон содержит исполняемый код, но доверие не выдано: "
    "запустите в терминале или передайте --trust"
)

_NO_TRUST_MESSAGE = (
    "Получен флаг --no-trust: шаблон содержит исполняемый код, выполнение отменено"
)

_CONSENT_DENIED_MESSAGE = (
    "Доверие к исполняемому коду шаблона не выдано: выполнение плагинов отменено"
)


@dataclass
class _PluginSet:
    """The manifest's plugin set resolved against the template source."""

    manifest_path: Path
    files: list[tuple[PluginSpec, Path]]


def _find_manifest_path(tpl_path: Path) -> Path | None:
    """Locate the manifest the same way :class:`ProjectTemplate` does.

    The ``exists()`` check (not ``is_file()``) deliberately mirrors
    ``ProjectTemplate._find_manifest`` so both sites always agree on
    whether a manifest is present - even for a pathological directory
    named ``manifest.yml``, which the loader then reports its own way.

    ``None`` means the template root carries no manifest at all, hence no
    plugins: the runner degenerates to a no-op without touching the
    trust store or the runtime.
    """
    for name in MANIFEST_NAMES:
        candidate = tpl_path / name
        if candidate.exists():
            return candidate
    return None


def _public_payload(
    specs: Sequence[TemplateVariable], values: TemplateValues
) -> dict[str, str | list[str]]:
    """Values visible to plugins: password-kind values never leave the host."""
    kinds = {spec.name: spec.kind for spec in specs}
    return {
        key: value
        for key, value in values.items()
        if kinds.get(key) != _PASSWORD_KIND
    }


def _capabilities(files: list[tuple[PluginSpec, Path]]) -> list[str]:
    """Union of declared capabilities in manifest order, deduplicated."""
    capabilities: list[str] = []
    for spec, _ in files:
        for capability in spec.capabilities:
            if capability not in capabilities:
                capabilities.append(capability)
    return capabilities


def _require_result(response: OpResponse, op: str) -> dict[str, str]:
    """Validate a ``compute``/``before_render`` response and return its result.

    An ``ok: false`` answer is the worker's authoritative report that the
    plugin itself failed, so it maps to
    :class:`PluginExecutionException`; a success answer without a
    well-formed string map is a protocol violation instead.
    """
    if not response.ok:
        raise PluginExecutionException(
            response.error or f"Плагин завершился с ошибкой ({op})"
        )
    result = response.result
    if result is None or not all(
        isinstance(value, str) for value in result.values()
    ):
        raise PluginProtocolException(
            f"Плагин вернул некорректный результат операции '{op}'"
        )
    return result


class PluginRunner:
    """Resolves trust for the manifest's plugin set and runs its ops."""

    def __init__(
        self,
        runtime: PluginRuntime,
        trust_manager: TrustManager,
        consent: Callable[..., str] | None,
    ) -> None:
        self._runtime = runtime
        self._trust_manager = trust_manager
        self._consent = consent
        # Granted (identity, plugin_hash) pairs: consent is asked once per
        # template run and reused by run_post_render. A changed plugin
        # hash keys differently, so modified code re-triggers resolution.
        self._granted: set[tuple[str, str]] = set()

    def run_pre_render(
        self,
        specs: Sequence[TemplateVariable],
        identity: str,
        template_name: str,
        tpl_path: Path,
        values: TemplateValues,
        *,
        trust_flag: bool | None,
        interactive: bool,
    ) -> TemplateValues:
        """Run ``compute``/``before_render`` ops, merging results into values."""
        plugin_set = self._prepare(
            identity,
            template_name,
            tpl_path,
            trust_flag=trust_flag,
            interactive=interactive,
        )
        if plugin_set is None:
            return values
        for op in _PRE_RENDER_OPS:
            for spec, plugin_path in plugin_set.files:
                if op not in spec.entrypoints:
                    continue
                # Rebuilt per op so earlier results are visible to later
                # ops while password values stay excluded.
                payload = _public_payload(specs, values)
                response = self._execute(spec, plugin_path, op, payload)
                values.update(_require_result(response, op))
        return values

    def run_post_render(
        self,
        specs: Sequence[TemplateVariable],
        identity: str,
        template_name: str,
        tpl_path: Path,
        values: TemplateValues,
        *,
        trust_flag: bool | None,
        interactive: bool,
        dest: Path,
    ) -> None:
        """Run ``after_generate`` ops; never touches the generated project.

        A post-hook failure is reported as
        :class:`PluginExecutionException` and rolled back by nobody:
        the project stays on disk (the cli layer reports it).
        """
        plugin_set = self._prepare(
            identity,
            template_name,
            tpl_path,
            trust_flag=trust_flag,
            interactive=interactive,
        )
        if plugin_set is None:
            return
        for spec, plugin_path in plugin_set.files:
            if _POST_RENDER_OP not in spec.entrypoints:
                continue
            payload = _public_payload(specs, values)
            # "dest" is a reserved payload key: the worker reads the
            # generated project's destination from it, shadowing any user
            # variable named "dest" by contract.
            payload["dest"] = str(dest)
            self._execute_post(spec, plugin_path, payload)

    def _prepare(
        self,
        identity: str,
        template_name: str,
        tpl_path: Path,
        *,
        trust_flag: bool | None,
        interactive: bool,
    ) -> _PluginSet | None:
        """Resolve, lint and authorize the template's plugin set.

        Returns ``None`` when the template declares no plugins: the
        zero-overhead path with no lint, no trust resolution and no
        execution.
        """
        manifest_path = _find_manifest_path(tpl_path)
        if manifest_path is None:
            return None
        manifest = ProjectTemplate(tpl_path).manifest
        if not manifest.plugins:
            return None
        files: list[tuple[PluginSpec, Path]] = []
        for spec in manifest.plugins:
            plugin_path = tpl_path / spec.path
            if not plugin_path.is_file():
                raise InvalidManifestException(
                    manifest_path, f"Файл плагина '{spec.path}' не найден"
                )
            files.append((spec, plugin_path))
        for _, plugin_path in files:
            lint_plugin(plugin_path)
        plugin_hash = hash_plugin_files(tpl_path, [spec.path for spec, _ in files])
        self._resolve_consent(
            identity,
            plugin_hash,
            template_name,
            plugin_files=[spec.path for spec, _ in files],
            capabilities=_capabilities(files),
            trust_flag=trust_flag,
            interactive=interactive,
        )
        return _PluginSet(manifest_path=manifest_path, files=files)

    def _resolve_consent(
        self,
        identity: str,
        plugin_hash: str,
        template_name: str,
        *,
        plugin_files: list[str],
        capabilities: list[str],
        trust_flag: bool | None,
        interactive: bool,
    ) -> None:
        """Grant or refuse execution, in the pinned resolution order.

        An explicit ``--no-trust`` aborts first, then stored trust
        (silent), then the interactive consent prompt, then the one-shot
        ``--trust`` flag, otherwise fail closed.
        """
        if trust_flag is False:
            # Spec §6: --no-trust aborts whenever plugins are present;
            # neither stored trust nor a prompt may override it.
            raise UntrustedPluginException(_NO_TRUST_MESSAGE)
        key = (identity, plugin_hash)
        if key in self._granted:
            return
        if self._trust_manager.is_trusted(identity, plugin_hash):
            self._granted.add(key)
            return
        if interactive and self._consent is not None:
            decision = self._consent(
                template_name, identity, plugin_files, capabilities
            )
            if decision in ("remember", "once"):
                if decision == "remember":
                    self._trust_manager.remember(identity, plugin_hash)
                self._granted.add(key)
                return
            # "deny" and any unknown answer fail closed.
            raise UntrustedPluginException(_CONSENT_DENIED_MESSAGE)
        if trust_flag is True:
            # One-shot approval for this run: never persisted.
            self._granted.add(key)
            return
        raise UntrustedPluginException(_FAIL_CLOSED_MESSAGE)

    def _execute(
        self,
        spec: PluginSpec,
        plugin_path: Path,
        op: str,
        payload: dict[str, str | list[str]],
    ) -> OpResponse:
        """Run one op in the sandbox with a fresh per-op scratch dir."""
        request = OpRequest(
            protocol_version=PROTOCOL_VERSION,
            op=op,
            name=spec.path,
            payload=payload,
        )
        scratch = Path(tempfile.mkdtemp(prefix="jforge-plugin-scratch-"))
        try:
            return self._runtime.run(
                plugin_path,
                request,
                scratch=scratch,
                allow_network="network" in spec.capabilities,
            )
        finally:
            shutil.rmtree(scratch, ignore_errors=True)

    def _execute_post(
        self,
        spec: PluginSpec,
        plugin_path: Path,
        payload: dict[str, str | list[str]],
    ) -> None:
        """Run one ``after_generate`` op, mapping failures to execution errors.

        The project is already generated, so every post-hook failure is
        surfaced as :class:`PluginExecutionException` for the cli layer
        to report - including a declared-but-unavailable network
        capability, which pre-render passes through unchanged. Nothing is
        deleted or rolled back here.
        """
        try:
            response = self._execute(spec, plugin_path, _POST_RENDER_OP, payload)
        except PluginProtocolException as exc:
            raise PluginExecutionException(
                f"Плагин after_generate вернул некорректный ответ: {exc}"
            ) from exc
        except PluginNetworkUnavailableException as exc:
            raise PluginExecutionException(
                f"Плагин after_generate запросил недоступную сеть: {exc}"
            ) from exc
        if not response.ok:
            raise PluginExecutionException(
                response.error or "Плагин after_generate завершился с ошибкой"
            )
