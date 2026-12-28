import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from types import ModuleType, TracebackType
from typing import Any, NoReturn

import pytest
from typer.testing import CliRunner

import jforge.cli.commands.create as create_module
import jforge.cli.dependencies as dependencies_module
from jforge.exceptions import JForgeException
from jforge.exceptions.manifest import (
    IllegalManifestExtensionException,
    InvalidManifestException,
    MultipleManifestException,
    NoManifestException,
)
from jforge.exceptions.plugins import (
    PluginExecutionException,
    PluginLintException,
    PluginNetworkUnavailableException,
    PluginProtocolException,
    UntrustedPluginException,
)
from jforge.exceptions.prompt import (
    ComputedVariablePresetException,
    InvalidPresetValueException,
    MissingVariableValueException,
    UnknownVariableException,
)
from jforge.exceptions.repository import (
    RepositoryBranchCheckoutException,
    RepositoryCloneException,
    TemplateSourceNotFoundException,
)
from jforge.exceptions.template import (
    ComputedCycleException,
    ComputedRenderException,
    DestinationInsideTemplateSourceException,
    DestinationNotEmptyException,
    InvalidTemplateSourceException,
    MavenExtraMissingException,
    MavenResolutionException,
    NoSourceDirException,
    TemplateRenderException,
)
from jforge.main import app
from jforge.plugins import worker as worker_module
from jforge.plugins.protocol import OpRequest, OpResponse, decode_response, encode_request
from jforge.service.generation import GenerationService


class FakePath:
    """questionary.path stand-in resolving to a preset destination."""

    def __init__(self, dest: Path) -> None:
        self._dest = dest

    def ask(self) -> str:
        return str(self._dest)


@pytest.fixture
def config_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    def fake_user_data_dir(app_name: str) -> str:
        return str(tmp_path / "data")

    monkeypatch.setattr("jforge.config.local_config.user_data_dir", fake_user_data_dir)
    return tmp_path / "data"


@pytest.fixture
def template(tmp_path: Path) -> Path:
    root = tmp_path / "template"
    root.mkdir()
    (root / "manifest.yml").write_text(
        "meta:\n"
        "  name: demo\n"
        "variables:\n"
        "  - name: service_name\n"
        "    prompt: Название сервиса\n"
        "  - name: port\n"
        '    default: "8080"\n',
        encoding="utf-8",
    )
    (root / "src" / "{{ service_name }}").mkdir(parents=True)
    (root / "src" / "{{ service_name }}" / "app.py").write_text(
        "port={{ port }}\n", encoding="utf-8"
    )
    return root


class FakeRuntime:
    """``PluginRuntime`` double: the real worker in a host subprocess.

    Mirrors ``tests/test_plugins/test_runner.py`` so create's plugin seam is
    exercised over the true host-worker protocol without the wasm asset.
    """

    def __init__(self) -> None:
        self.calls: list[tuple[Path, OpRequest]] = []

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
            [sys.executable, str(worker_module.__file__), str(plugin_path), str(scratch)],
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


class ConsentStub:
    """Test double for the cli ``ask_consent`` callable."""

    def __init__(self, decision: str) -> None:
        self.decision = decision
        self.calls: list[tuple[str, str, tuple[str, ...], tuple[str, ...]]] = []

    def __call__(
        self,
        template_name: str,
        identity: str,
        plugin_files: Sequence[str],
        capabilities: Sequence[str],
    ) -> str:
        self.calls.append((template_name, identity, tuple(plugin_files), tuple(capabilities)))
        return self.decision


class _InteractiveStdin:
    def isatty(self) -> bool:
        return True


class _InteractiveSys:
    """``sys`` stand-in whose stdin reports a TTY.

    CliRunner always replaces the real ``sys.stdin`` with a non-tty
    buffer, so create's ``sys.stdin.isatty()`` seam is faked per module.
    """

    def __init__(self) -> None:
        self.stdin = _InteractiveStdin()


def _write_computed_template(root: Path) -> None:
    (root / "manifest.yml").write_text(
        "meta:\n"
        "  name: demo\n"
        "variables:\n"
        "  - name: group_id\n"
        "  - name: group_path\n"
        "    computed: \"group/{{ group_id | replace('.', '/') }}\"\n",
        encoding="utf-8",
    )
    artifact = root / "src" / "{{ group_path }}" / "app.txt"
    artifact.parent.mkdir(parents=True)
    artifact.write_text("group={{ group_path }}\n", encoding="utf-8")


def _write_maven_template(root: Path) -> None:
    (root / "manifest.yml").write_text(
        "meta:\n"
        "  name: demo\n"
        "variables:\n"
        "  - name: spring_web\n"
        "    type: maven\n"
        "    artifact: org.springframework:spring-web\n"
        "    repo: https://example.invalid/m2\n"
        "    channel: release\n",
        encoding="utf-8",
    )
    (root / "src").mkdir()
    (root / "src" / "build.txt").write_text("spring_web={{ spring_web }}\n", encoding="utf-8")


_COMPUTE_PLUGIN = "\n".join(
    [
        "def compute(values, scratch):",
        "    return {'greeting': 'hello ' + values['app_name']}",
    ]
)

_FAILING_POST_PLUGIN = "\n".join(
    [
        "def after_generate(dest, values, scratch):",
        "    raise RuntimeError('post boom')",
    ]
)


def _write_compute_plugin_template(root: Path) -> None:
    manifest = "\n".join(
        [
            "meta:",
            "  name: demo",
            "variables:",
            "  - name: app_name",
            "plugins:",
            "  - path: plugins/hooks.py",
            "    entrypoints: [compute]",
        ]
    )
    (root / "manifest.yml").write_text(manifest + "\n", encoding="utf-8")
    (root / "plugins").mkdir()
    (root / "plugins" / "hooks.py").write_text(_COMPUTE_PLUGIN + "\n", encoding="utf-8")
    (root / "src").mkdir()
    (root / "src" / "hello.txt").write_text("{{ greeting }}\n", encoding="utf-8")


def _write_post_plugin_template(root: Path) -> None:
    manifest = "\n".join(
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
    (root / "manifest.yml").write_text(manifest + "\n", encoding="utf-8")
    (root / "plugins").mkdir()
    (root / "plugins" / "post.py").write_text(_FAILING_POST_PLUGIN + "\n", encoding="utf-8")
    (root / "src").mkdir()
    (root / "src" / "hello.txt").write_text("app={{ app_name }}\n", encoding="utf-8")


def test_create_noninteractive_success(config_dir: Path, template: Path, tmp_path: Path) -> None:
    dest = tmp_path / "dest"
    result = CliRunner().invoke(
        app,
        ["create", str(template), str(dest), "--set", "service_name=svc", "--set", "port=9000"],
    )
    assert result.exit_code == 0, result.output
    assert (dest / "svc" / "app.py").read_text(encoding="utf-8") == "port=9000\n"
    assert "Проект создан" in result.output


def test_direct_creates_reuse_single_cache_entry_and_refresh(
    config_dir: Path, template: Path, tmp_path: Path
) -> None:
    first_dest = tmp_path / "first"
    second_dest = tmp_path / "second"
    args = ["--set", "service_name=svc", "--set", "port=1"]

    first = CliRunner().invoke(app, ["create", str(template), str(first_dest), *args])
    assert first.exit_code == 0, first.output
    assert (first_dest / "svc" / "app.py").read_text(encoding="utf-8") == "port=1\n"

    (template / "src" / "{{ service_name }}" / "app.py").write_text(
        "port={{ port }} updated\n", encoding="utf-8"
    )
    second = CliRunner().invoke(app, ["create", str(template), str(second_dest), *args])
    assert second.exit_code == 0, second.output

    cache_entries = list((config_dir / "local").iterdir())
    assert len(cache_entries) == 1
    assert (second_dest / "svc" / "app.py").read_text(encoding="utf-8") == "port=1 updated\n"


def test_create_var_with_default_not_asked(
    config_dir: Path, template: Path, tmp_path: Path
) -> None:
    dest = tmp_path / "dest"
    result = CliRunner().invoke(
        app, ["create", str(template), str(dest), "--set", "service_name=svc"]
    )
    assert result.exit_code == 0, result.output
    assert (dest / "svc" / "app.py").read_text(encoding="utf-8") == "port=8080\n"


def test_create_missing_value_without_default_fails(config_dir: Path, tmp_path: Path) -> None:
    root = tmp_path / "template"
    root.mkdir()
    (root / "manifest.yml").write_text(
        "meta:\n  name: t\nvariables:\n  - name: a\n", encoding="utf-8"
    )
    (root / "src").mkdir()
    (root / "src" / "f.txt").write_text("x", encoding="utf-8")
    result = CliRunner().invoke(app, ["create", str(root), str(tmp_path / "dest")])
    assert result.exit_code == 1
    assert "a" in result.output


def test_create_malformed_set_flag(config_dir: Path, template: Path, tmp_path: Path) -> None:
    result = CliRunner().invoke(
        app, ["create", str(template), str(tmp_path / "dest"), "--set", "noequals"]
    )
    assert result.exit_code == 1
    assert "KEY=VALUE" in result.output


def test_create_unknown_set_variable(config_dir: Path, template: Path, tmp_path: Path) -> None:
    result = CliRunner().invoke(
        app, ["create", str(template), str(tmp_path / "dest"), "--set", "nope=1"]
    )
    assert result.exit_code == 1
    assert "nope" in result.output


@pytest.mark.parametrize("flag", ["--trust", "--no-trust"])
def test_create_accepts_trust_flags(
    config_dir: Path, template: Path, tmp_path: Path, flag: str
) -> None:
    dest = tmp_path / "dest"
    result = CliRunner().invoke(
        app,
        [
            "create",
            str(template),
            str(dest),
            flag,
            "--set",
            "service_name=svc",
            "--set",
            "port=1",
        ],
    )
    assert result.exit_code == 0, result.output


def test_create_computed_and_render(config_dir: Path, tmp_path: Path) -> None:
    root = tmp_path / "tpl"
    root.mkdir()
    _write_computed_template(root)
    dest = tmp_path / "dest"
    result = CliRunner().invoke(app, ["create", str(root), str(dest), "--set", "group_id=a.b"])
    assert result.exit_code == 0, result.output
    artifact = dest / "group" / "a" / "b" / "app.txt"
    assert artifact.read_text(encoding="utf-8") == "group=group/a/b\n"

    rejected = CliRunner().invoke(
        app, ["create", str(root), str(tmp_path / "other"), "--set", "group_path=x"]
    )
    assert rejected.exit_code == 1
    assert "group_path" in rejected.output
    assert "вычисляется автоматически" in rejected.output


def test_create_maven_pinned_skips_network(config_dir: Path, tmp_path: Path) -> None:
    root = tmp_path / "tpl"
    root.mkdir()
    _write_maven_template(root)
    dest = tmp_path / "dest"
    result = CliRunner().invoke(app, ["create", str(root), str(dest), "--set", "spring_web=1.2.3"])
    assert result.exit_code == 0, result.output
    assert (dest / "build.txt").read_text(encoding="utf-8") == "spring_web=1.2.3\n"


def _write_when_broken_template(root: Path) -> None:
    (root / "manifest.yml").write_text(
        "meta:\n"
        "  name: demo\n"
        "variables:\n"
        "  - name: required_services\n"
        "    kind: multiselect\n"
        "    options: [a]\n"
        "  - name: spring_web\n"
        "    type: maven\n"
        "    artifact: org.springframework:spring-web\n"
        "    repo: https://example.invalid/m2\n"
        "    channel: release\n"
        "    when: \"'a' in nope\"\n",
        encoding="utf-8",
    )
    (root / "src").mkdir()
    (root / "src" / "build.txt").write_text("spring_web={{ spring_web }}\n", encoding="utf-8")


def test_create_when_evaluation_failure_reported(config_dir: Path, tmp_path: Path) -> None:
    root = tmp_path / "tpl"
    root.mkdir()
    _write_when_broken_template(root)
    dest = tmp_path / "dest"
    result = CliRunner().invoke(
        app, ["create", str(root), str(dest), "--set", "required_services="]
    )
    assert result.exit_code == 1
    assert "Ошибка вычисления условия when" in result.output
    assert not dest.exists()


def test_create_plugin_end_to_end(
    config_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "tpl"
    root.mkdir()
    _write_compute_plugin_template(root)
    runtime = FakeRuntime()

    def fake_runtime() -> FakeRuntime:
        return runtime

    monkeypatch.setattr(dependencies_module, "PluginRuntime", fake_runtime)
    consent = ConsentStub("once")
    monkeypatch.setattr(dependencies_module, "ask_consent", consent)
    monkeypatch.setattr(create_module, "sys", _InteractiveSys())
    dest = tmp_path / "dest"
    result = CliRunner().invoke(app, ["create", str(root), str(dest), "--set", "app_name=svc"])
    assert result.exit_code == 0, result.output
    assert (dest / "hello.txt").read_text(encoding="utf-8") == "hello svc\n"
    assert len(consent.calls) == 1
    assert consent.calls[0][0] == "demo"
    assert consent.calls[0][2] == ("plugins/hooks.py",)
    assert consent.calls[0][3] == ()
    assert len(runtime.calls) == 1


def test_create_plugin_non_tty_aborts(config_dir: Path, tmp_path: Path) -> None:
    root = tmp_path / "tpl"
    root.mkdir()
    _write_compute_plugin_template(root)
    dest = tmp_path / "dest"
    result = CliRunner().invoke(app, ["create", str(root), str(dest), "--set", "app_name=svc"])
    assert result.exit_code == 1
    assert "доверие не выдано" in result.output
    assert not dest.exists()


def test_post_hook_failure_keeps_project(
    config_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "tpl"
    root.mkdir()
    _write_post_plugin_template(root)

    def fake_runtime() -> FakeRuntime:
        return FakeRuntime()

    monkeypatch.setattr(dependencies_module, "PluginRuntime", fake_runtime)
    monkeypatch.setattr(dependencies_module, "ask_consent", ConsentStub("once"))
    monkeypatch.setattr(create_module, "sys", _InteractiveSys())
    dest = tmp_path / "dest"
    result = CliRunner().invoke(app, ["create", str(root), str(dest), "--set", "app_name=svc"])
    assert result.exit_code == 1
    assert "пост-хук" in result.output
    assert "post boom" in result.output
    # The generated project stays: a post-hook failure is never a rollback.
    assert (dest / "hello.txt").read_text(encoding="utf-8") == "app=svc\n"


_PLUGIN_EXCEPTION_CASES = (
    ("PluginLintException", lambda: PluginLintException("плагин не прошёл проверку")),
    ("PluginExecutionException", lambda: PluginExecutionException("compute boom")),
    ("PluginProtocolException", lambda: PluginProtocolException("нарушен протокол")),
    (
        "UntrustedPluginException",
        lambda: UntrustedPluginException("доверие не выдано"),
    ),
    (
        "PluginNetworkUnavailableException",
        lambda: PluginNetworkUnavailableException("сеть недоступна"),
    ),
)


@pytest.mark.parametrize(
    "make_exception",
    [case[1] for case in _PLUGIN_EXCEPTION_CASES],
    ids=[case[0] for case in _PLUGIN_EXCEPTION_CASES],
)
def test_plugin_exception_is_echoed_and_exits_1(
    config_dir: Path,
    template: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    make_exception: Callable[[], Exception],
) -> None:
    exc = make_exception()

    class _RaisingRunner:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def run_pre_render(self, *args: object, **kwargs: object) -> NoReturn:
            raise exc

    monkeypatch.setattr(dependencies_module, "PluginRunner", _RaisingRunner)
    result = CliRunner().invoke(
        app,
        [
            "create",
            str(template),
            str(tmp_path / "dest"),
            "--set",
            "service_name=svc",
            "--set",
            "port=1",
        ],
    )
    assert result.exit_code == 1
    assert str(exc) in result.output


def test_create_without_template_and_no_registered(config_dir: Path, tmp_path: Path) -> None:
    result = CliRunner().invoke(app, ["create"])
    assert result.exit_code == 1
    assert "jforge repo add" in result.output


def _snapshot(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file()
    }


def test_create_dest_inside_source_rejected_and_source_untouched(
    config_dir: Path, template: Path, tmp_path: Path
) -> None:
    before = _snapshot(template)
    dest = template / "generated"
    result = CliRunner().invoke(
        app,
        ["create", str(template), str(dest), "--set", "service_name=svc", "--set", "port=1"],
    )
    assert result.exit_code == 1
    assert "Целевая папка" in result.output
    assert str(dest) in result.output
    assert str(template) in result.output
    assert not dest.exists()
    assert _snapshot(template) == before


def test_create_dest_equal_to_source_rejected_and_source_untouched(
    config_dir: Path, template: Path, tmp_path: Path
) -> None:
    before_files = _snapshot(template)
    before_tree = sorted(path.relative_to(template).as_posix() for path in template.rglob("*"))
    result = CliRunner().invoke(
        app,
        [
            "create",
            str(template),
            str(template),
            "--set",
            "service_name=svc",
            "--set",
            "port=1",
        ],
    )
    assert result.exit_code == 1
    assert "Целевая папка" in result.output
    assert "не может совпадать с исходной папкой шаблона" in result.output
    assert str(template) in result.output
    assert _snapshot(template) == before_files
    assert (
        sorted(path.relative_to(template).as_posix() for path in template.rglob("*")) == before_tree
    )


def test_create_unresolvable_template_source(config_dir: Path, tmp_path: Path) -> None:
    result = CliRunner().invoke(
        app, ["create", str(tmp_path / "missing-template"), str(tmp_path / "dest")]
    )
    assert result.exit_code == 1
    assert "не является существующей папкой" in result.output


def test_create_dest_prompt_when_dest_omitted(
    config_dir: Path, template: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import questionary

    dest = tmp_path / "dest"

    def fake_path(*args: object, **kwargs: object) -> FakePath:
        return FakePath(dest)

    monkeypatch.setattr(questionary, "path", fake_path)
    result = CliRunner().invoke(
        app, ["create", str(template), "--set", "service_name=svc", "--set", "port=1"]
    )
    assert result.exit_code == 0, result.output
    assert (dest / "svc" / "app.py").exists()


def test_create_from_registered_repository(
    config_dir: Path, template: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import questionary

    from jforge.config.local_config import LocalConfigManager
    from jforge.dto.config.repository import LocalRepositoryMeta, RepositoryMeta
    from jforge.service.repository_manager import RepositoryManager

    meta = LocalRepositoryMeta(path=template)
    RepositoryManager(LocalConfigManager()).add(meta)
    dest = tmp_path / "dest"

    def fake_path(*args: object, **kwargs: object) -> FakePath:
        return FakePath(dest)

    monkeypatch.setattr(questionary, "path", fake_path)

    def fake_select(metas: Sequence[RepositoryMeta]) -> RepositoryMeta:
        return meta

    monkeypatch.setattr("jforge.cli.commands.create.select_registered_repository", fake_select)
    result = CliRunner().invoke(app, ["create", "--set", "service_name=svc", "--set", "port=1"])
    assert result.exit_code == 0, result.output
    assert (tmp_path / "dest" / "svc" / "app.py").exists()


def test_create_constructs_config_manager_once(
    config_dir: Path, template: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import jforge.cli.dependencies as dependencies_module
    from jforge.config.local_config import LocalConfigManager

    original = dependencies_module.LocalConfigManager
    constructions: list[int] = []

    def counting_local_config_manager(*args: Any, **kwargs: Any) -> LocalConfigManager:
        constructions.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(dependencies_module, "LocalConfigManager", counting_local_config_manager)
    result = CliRunner().invoke(
        app,
        [
            "create",
            str(template),
            str(tmp_path / "dest"),
            "--set",
            "service_name=svc",
            "--set",
            "port=1",
        ],
    )
    assert result.exit_code == 0, result.output
    assert len(constructions) == 1


def test_create_dest_prompt_cancelled(
    config_dir: Path, template: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import questionary

    from jforge.config.local_config import LocalConfigManager
    from jforge.dto.config.repository import LocalRepositoryMeta
    from jforge.service.repository_manager import RepositoryManager

    meta = LocalRepositoryMeta(path=template)
    RepositoryManager(LocalConfigManager()).add(meta)

    class FakeSelect:
        def __init__(self, message: object, **kwargs: object) -> None:
            pass

        def ask(self) -> LocalRepositoryMeta:
            return meta

    def raise_keyboard_interrupt(*args: object, **kwargs: object) -> NoReturn:
        raise KeyboardInterrupt()

    def fake_select(*args: object, **kwargs: object) -> FakeSelect:
        return FakeSelect(*args, **kwargs)

    monkeypatch.setattr(questionary, "select", fake_select)
    monkeypatch.setattr(questionary, "path", raise_keyboard_interrupt)
    result = CliRunner().invoke(app, ["create", "--set", "service_name=svc", "--set", "port=1"])
    assert result.exit_code == 1
    assert "Отменено" in result.output


class _RaisingRepository:
    def __init__(self, exc: Exception) -> None:
        self._exc = exc

    def __enter__(self) -> NoReturn:
        raise self._exc

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> bool:
        return False


_ExceptionFactory = Callable[[], Exception]

_ExceptionOwner = type[GenerationService] | ModuleType

_DomainExceptionCase = tuple[str, _ExceptionFactory, _ExceptionOwner, str, bool]

_DOMAIN_EXCEPTION_CASES: tuple[_DomainExceptionCase, ...] = (
    (
        "NoManifestException",
        lambda: NoManifestException(),
        GenerationService,
        "get_variable_specs",
        False,
    ),
    (
        "MultipleManifestException",
        lambda: MultipleManifestException("несколько манифестов"),
        GenerationService,
        "get_variable_specs",
        False,
    ),
    (
        "InvalidManifestException",
        lambda: InvalidManifestException(Path("manifest.yml"), "битый манифест"),
        GenerationService,
        "get_variable_specs",
        False,
    ),
    (
        "IllegalManifestExtensionException",
        lambda: IllegalManifestExtensionException(),
        GenerationService,
        "get_variable_specs",
        False,
    ),
    (
        "InvalidTemplateSourceException",
        lambda: InvalidTemplateSourceException("нет-источника"),
        GenerationService,
        "resolve_template_meta",
        False,
    ),
    (
        "DestinationInsideTemplateSourceException",
        lambda: DestinationInsideTemplateSourceException(Path("dest-путь"), Path("src-путь")),
        GenerationService,
        "ensure_dest_not_in_source",
        False,
    ),
    (
        "DestinationNotEmptyException",
        lambda: DestinationNotEmptyException(Path("dest-путь")),
        GenerationService,
        "generate",
        False,
    ),
    (
        "TemplateRenderException",
        lambda: TemplateRenderException("ошибка рендера"),
        GenerationService,
        "generate",
        False,
    ),
    (
        "NoSourceDirException",
        lambda: NoSourceDirException(Path("шаблон-без-src")),
        GenerationService,
        "generate",
        False,
    ),
    (
        "ComputedCycleException",
        lambda: ComputedCycleException("циклическая зависимость"),
        GenerationService,
        "resolve_values",
        False,
    ),
    (
        "ComputedRenderException",
        lambda: ComputedRenderException("ошибка вычисления"),
        GenerationService,
        "resolve_values",
        False,
    ),
    (
        "MavenExtraMissingException",
        lambda: MavenExtraMissingException("установите extra"),
        GenerationService,
        "resolve_values",
        False,
    ),
    (
        "MavenResolutionException",
        lambda: MavenResolutionException("не удалось загрузить metadata"),
        GenerationService,
        "resolve_values",
        False,
    ),
    (
        "TemplateSourceNotFoundException",
        lambda: TemplateSourceNotFoundException(Path("нет-папки")),
        create_module,
        "open_repository",
        True,
    ),
    (
        "RepositoryCloneException",
        lambda: RepositoryCloneException("https://example.invalid/repo.git"),
        create_module,
        "open_repository",
        True,
    ),
    (
        "RepositoryBranchCheckoutException",
        lambda: RepositoryBranchCheckoutException("main", "https://example.invalid/repo.git"),
        create_module,
        "open_repository",
        True,
    ),
    (
        "UnknownVariableException",
        lambda: UnknownVariableException("неизвестная переменная"),
        create_module,
        "ask_variables",
        False,
    ),
    (
        "MissingVariableValueException",
        lambda: MissingVariableValueException("переменная не задана"),
        create_module,
        "ask_variables",
        False,
    ),
    (
        "ComputedVariablePresetException",
        lambda: ComputedVariablePresetException("вычисляется автоматически"),
        create_module,
        "ask_variables",
        False,
    ),
    (
        "InvalidPresetValueException",
        lambda: InvalidPresetValueException("некорректное значение"),
        create_module,
        "ask_variables",
        False,
    ),
)


@pytest.mark.parametrize(
    ("make_exception", "owner", "attr", "via_enter"),
    [case[1:] for case in _DOMAIN_EXCEPTION_CASES],
    ids=[case[0] for case in _DOMAIN_EXCEPTION_CASES],
)
def test_domain_exception_is_echoed_and_exits_1(
    config_dir: Path,
    template: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    make_exception: Callable[[], Exception],
    owner: type[GenerationService] | ModuleType,
    attr: str,
    via_enter: bool,
) -> None:
    exc = make_exception()
    if via_enter:

        def fake_open_repository(*args: object, **kwargs: object) -> _RaisingRepository:
            return _RaisingRepository(exc)

        monkeypatch.setattr(owner, attr, fake_open_repository)
    else:

        def raiser(*args: object, **kwargs: object) -> NoReturn:
            raise exc

        monkeypatch.setattr(owner, attr, raiser)

    result = CliRunner().invoke(
        app,
        [
            "create",
            str(template),
            str(tmp_path / "dest"),
            "--set",
            "service_name=svc",
            "--set",
            "port=1",
        ],
    )
    assert result.exit_code == 1
    assert str(exc) in result.output


def test_fresh_domain_exception_is_caught_without_tuple_maintenance(
    config_dir: Path,
    template: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A new JForgeException subclass must exit 1 even though no tuple lists it."""

    del config_dir

    class UnregisteredDomainException(JForgeException): ...

    def raiser(*_args: object, **_kwargs: object) -> NoReturn:
        raise UnregisteredDomainException("свежее доменное исключение")

    monkeypatch.setattr(create_module, "open_repository", raiser)
    result = CliRunner().invoke(
        app,
        [
            "create",
            str(template),
            str(tmp_path / "dest"),
            "--set",
            "service_name=svc",
            "--set",
            "port=1",
        ],
    )
    assert result.exit_code == 1
    assert "свежее доменное исключение" in result.output


def test_non_domain_runtime_error_propagates(
    config_dir: Path,
    template: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Builtin errors are programming defects: they must not be reported as domain failures."""

    del config_dir

    def raiser(*_args: object, **_kwargs: object) -> NoReturn:
        raise RuntimeError("внутренняя ошибка")

    monkeypatch.setattr(create_module, "open_repository", raiser)
    result = CliRunner().invoke(
        app,
        [
            "create",
            str(template),
            str(tmp_path / "dest"),
            "--set",
            "service_name=svc",
            "--set",
            "port=1",
        ],
    )
    assert isinstance(result.exception, RuntimeError)
    assert "внутренняя ошибка" not in result.output
