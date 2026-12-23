import pytest
from typer.testing import CliRunner

from jforge.main import app


class FakePath:
    """questionary.path stand-in resolving to a preset destination."""

    def __init__(self, dest):
        self._dest = dest

    def ask(self):
        return str(self._dest)


@pytest.fixture
def config_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "jforge.config.local_config.user_data_dir", lambda _: str(tmp_path / "data")
    )
    return tmp_path / "data"


@pytest.fixture
def template(tmp_path):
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
    (root / "{{ service_name }}").mkdir()
    (root / "{{ service_name }}" / "app.py").write_text("port={{ port }}\n", encoding="utf-8")
    return root


def test_create_noninteractive_success(config_dir, template, tmp_path):
    dest = tmp_path / "dest"
    result = CliRunner().invoke(
        app,
        ["create", str(template), str(dest), "--set", "service_name=svc", "--set", "port=9000"],
    )
    assert result.exit_code == 0, result.output
    assert (dest / "svc" / "app.py").read_text(encoding="utf-8") == "port=9000\n"
    assert "Проект создан" in result.output


def test_direct_creates_reuse_single_cache_entry_and_refresh(config_dir, template, tmp_path):
    first_dest = tmp_path / "first"
    second_dest = tmp_path / "second"
    args = ["--set", "service_name=svc", "--set", "port=1"]

    first = CliRunner().invoke(app, ["create", str(template), str(first_dest), *args])
    assert first.exit_code == 0, first.output
    assert (first_dest / "svc" / "app.py").read_text(encoding="utf-8") == "port=1\n"

    (template / "{{ service_name }}" / "app.py").write_text(
        "port={{ port }} updated\n", encoding="utf-8"
    )
    second = CliRunner().invoke(app, ["create", str(template), str(second_dest), *args])
    assert second.exit_code == 0, second.output

    cache_entries = list((config_dir / "local").iterdir())
    assert len(cache_entries) == 1
    assert (second_dest / "svc" / "app.py").read_text(encoding="utf-8") == "port=1 updated\n"


def test_create_var_with_default_not_asked(config_dir, template, tmp_path):
    dest = tmp_path / "dest"
    result = CliRunner().invoke(app, ["create", str(template), str(dest), "--set", "service_name=svc"])
    assert result.exit_code == 0, result.output
    assert (dest / "svc" / "app.py").read_text(encoding="utf-8") == "port=8080\n"


def test_create_missing_value_without_default_fails(config_dir, tmp_path):
    root = tmp_path / "template"
    root.mkdir()
    (root / "manifest.yml").write_text("meta:\n  name: t\nvariables:\n  - name: a\n", encoding="utf-8")
    (root / "f.txt").write_text("x", encoding="utf-8")
    result = CliRunner().invoke(app, ["create", str(root), str(tmp_path / "dest")])
    assert result.exit_code == 1
    assert "a" in result.output


def test_create_malformed_set_flag(config_dir, template, tmp_path):
    result = CliRunner().invoke(app, ["create", str(template), str(tmp_path / "dest"), "--set", "noequals"])
    assert result.exit_code == 1
    assert "KEY=VALUE" in result.output


def test_create_unknown_set_variable(config_dir, template, tmp_path):
    result = CliRunner().invoke(app, ["create", str(template), str(tmp_path / "dest"), "--set", "nope=1"])
    assert result.exit_code == 1
    assert "nope" in result.output


def test_create_without_template_and_no_registered(config_dir, tmp_path):
    result = CliRunner().invoke(app, ["create"])
    assert result.exit_code == 1
    assert "jforge repo add" in result.output


def _snapshot(root):
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file()
    }


def test_create_dest_inside_source_rejected_and_source_untouched(
    config_dir, template, tmp_path
):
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


def test_create_unresolvable_template_source(config_dir, tmp_path):
    result = CliRunner().invoke(
        app, ["create", str(tmp_path / "missing-template"), str(tmp_path / "dest")]
    )
    assert result.exit_code == 1
    assert "не является существующей папкой" in result.output


def test_create_dest_prompt_when_dest_omitted(config_dir, template, tmp_path, monkeypatch):
    import questionary

    dest = tmp_path / "dest"
    monkeypatch.setattr(questionary, "path", lambda *a, **k: FakePath(dest))
    result = CliRunner().invoke(
        app, ["create", str(template), "--set", "service_name=svc", "--set", "port=1"]
    )
    assert result.exit_code == 0, result.output
    assert (dest / "svc" / "app.py").exists()


def test_create_from_registered_repository(config_dir, template, tmp_path, monkeypatch):
    import questionary

    from jforge.config.local_config import LocalConfigManager
    from jforge.dto.config.repository import LocalRepositoryMeta
    from jforge.service.repository_manager import RepositoryManager

    meta = LocalRepositoryMeta(path=template)
    RepositoryManager(LocalConfigManager()).add(meta)
    dest = tmp_path / "dest"
    monkeypatch.setattr(questionary, "path", lambda *a, **k: FakePath(dest))
    monkeypatch.setattr(
        "jforge.cli.commands.create.select_registered_repository", lambda metas: meta
    )
    result = CliRunner().invoke(
        app, ["create", "--set", "service_name=svc", "--set", "port=1"]
    )
    assert result.exit_code == 0, result.output
    assert (tmp_path / "dest" / "svc" / "app.py").exists()


def test_create_constructs_config_manager_once(
    config_dir, template, tmp_path, monkeypatch
):
    import jforge.cli.commands.create as create_module

    original = create_module.LocalConfigManager
    constructions = []

    def counting_local_config_manager(*args, **kwargs):
        constructions.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(
        create_module, "LocalConfigManager", counting_local_config_manager
    )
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


def test_create_dest_prompt_cancelled(config_dir, template, tmp_path, monkeypatch):
    import questionary

    from jforge.config.local_config import LocalConfigManager
    from jforge.dto.config.repository import LocalRepositoryMeta
    from jforge.service.repository_manager import RepositoryManager

    meta = LocalRepositoryMeta(path=template)
    RepositoryManager(LocalConfigManager()).add(meta)

    class FakeSelect:
        def __init__(self, message, **kwargs):
            pass

        def ask(self):
            return meta

    def raise_keyboard_interrupt(*args, **kwargs):
        raise KeyboardInterrupt()

    monkeypatch.setattr(questionary, "select", lambda *a, **k: FakeSelect(*a, **k))
    monkeypatch.setattr(questionary, "path", raise_keyboard_interrupt)
    result = CliRunner().invoke(
        app, ["create", "--set", "service_name=svc", "--set", "port=1"]
    )
    assert result.exit_code == 1
    assert "Отменено" in result.output
