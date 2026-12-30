import re
from pathlib import Path
from typing import cast, override

import pytest
from jinja2.exceptions import UndefinedError

from jforge.exceptions.template import (
    DestinationNotEmptyException,
    InvalidTemplateConfigException,
    NoSourceDirException,
    TemplateRenderException,
)
from jforge.template.renderer import render_template
from jforge.template.types import TemplateValues


def test_missing_src_dir_raises(tmp_path: Path) -> None:
    root = tmp_path / "template"
    root.mkdir()
    (root / "manifest.yml").write_text("meta:\n  name: t\n", encoding="utf-8")
    dest = tmp_path / "dest"
    with pytest.raises(NoSourceDirException):
        render_template(root, dest, {})
    assert not dest.exists()


def test_src_as_file_raises(tmp_path: Path) -> None:
    root = tmp_path / "template"
    root.mkdir()
    (root / "manifest.yml").write_text("meta:\n  name: t\n", encoding="utf-8")
    (root / "src").write_text("не папка", encoding="utf-8")
    with pytest.raises(NoSourceDirException):
        render_template(root, tmp_path / "dest", {})


def test_content_outside_src_not_copied(tmp_path: Path) -> None:
    root = tmp_path / "template"
    root.mkdir()
    (root / "manifest.yml").write_text("meta:\n  name: t\n", encoding="utf-8")
    (root / "README.md").write_text("документация репозитория", encoding="utf-8")
    (root / "plugins").mkdir()
    (root / "plugins" / "hook.py").write_text("x", encoding="utf-8")
    (root / "src").mkdir()
    (root / "src" / "app.txt").write_text("v={{ v }}\n", encoding="utf-8")
    dest = tmp_path / "dest"
    render_template(root, dest, {"v": "1"})
    assert (dest / "app.txt").read_text(encoding="utf-8") == "v=1\n"
    assert not (dest / "README.md").exists()
    assert not (dest / "plugins").exists()


def test_block_tags_leave_no_blank_lines(tmp_path: Path) -> None:
    root = tmp_path / "template"
    root.mkdir()
    (root / "manifest.yml").write_text("meta:\n  name: t\n", encoding="utf-8")
    (root / "src").mkdir()
    (root / "src" / "app.txt").write_text(
        "a\n{% if flag %}\nvalue={{ flag }}\n{% endif %}\nb\n", encoding="utf-8"
    )
    dest = tmp_path / "dest"
    # Booleans sit outside the declared TemplateValues contract on purpose:
    # the renderer stringifies whatever value it gets, which is what is asserted.
    render_template(root, dest, cast(TemplateValues, {"flag": True}))
    assert (dest / "app.txt").read_text(encoding="utf-8") == "a\nvalue=True\nb\n"
    dest_false = tmp_path / "dest_false"
    render_template(root, dest_false, cast(TemplateValues, {"flag": False}))
    assert (dest_false / "app.txt").read_text(encoding="utf-8") == "a\nb\n"


@pytest.fixture
def template(tmp_path: Path) -> Path:
    root = tmp_path / "template"
    (root / "src" / "{{ service_name }}").mkdir(parents=True)
    (root / "manifest.yml").write_text("meta:\n  name: t\n", encoding="utf-8")
    (root / "src" / "{{ service_name }}" / "{{ service_name }}.py").write_text(
        "print('{{ service_name }} port={{ port }}')\n", encoding="utf-8"
    )
    (root / "src" / "{{ service_name }}" / "nested").mkdir()
    (root / "src" / "{{ service_name }}" / "nested" / "manifest.yml").write_text(
        "meta:\n  name: nested\n", encoding="utf-8"
    )
    (root / "src" / "{{ service_name }}" / "blob.bin").write_bytes(b"\x00\xff{{ service_name }}")
    return root


def test_renders_names_and_content(template: Path, tmp_path: Path) -> None:
    dest = tmp_path / "dest"
    render_template(template, dest, {"service_name": "svc", "port": "8080"})
    assert (dest / "svc" / "svc.py").read_text(encoding="utf-8") == "print('svc port=8080')\n"


def test_manifest_outside_src_not_copied_nested_kept(template: Path, tmp_path: Path) -> None:
    dest = tmp_path / "dest"
    render_template(template, dest, {"service_name": "svc", "port": "8080"})
    assert not (dest / "manifest.yml").exists()
    assert (dest / "svc" / "nested" / "manifest.yml").exists()


def test_binary_passthrough(template: Path, tmp_path: Path) -> None:
    dest = tmp_path / "dest"
    render_template(template, dest, {"service_name": "svc", "port": "8080"})
    assert (dest / "svc" / "blob.bin").read_bytes() == b"\x00\xff{{ service_name }}"


def test_undefined_variable_raises(template: Path, tmp_path: Path) -> None:
    rel = Path("{{ service_name }}") / "{{ service_name }}.py"
    with pytest.raises(TemplateRenderException, match=re.escape(f"Ошибка рендеринга {rel}: ")):
        render_template(template, tmp_path / "dest", {"service_name": "svc"})


def test_unsafe_segment_parent_ref(tmp_path: Path) -> None:
    root = tmp_path / "template"
    root.mkdir()
    (root / "src").mkdir()
    (root / "src" / "{{ name }}.txt").write_text("x", encoding="utf-8")
    message = "Небезопасное имя '../evil.txt' из сегмента '{{ name }}.txt' ({{ name }}.txt)"
    with pytest.raises(TemplateRenderException, match=re.escape(message)):
        render_template(root, tmp_path / "dest", {"name": "../evil"})


def test_multi_segment_render_creates_nested_dirs(tmp_path: Path) -> None:
    root = tmp_path / "template"
    root.mkdir()
    (root / "src").mkdir()
    (root / "src" / "{{ name }}.txt").write_text("x", encoding="utf-8")
    dest = tmp_path / "dest"
    render_template(root, dest, {"name": "a/b"})
    assert (dest / "a" / "b.txt").read_text(encoding="utf-8") == "x"
    dest2 = tmp_path / "dest2"
    render_template(root, dest2, {"name": "a\\b"})
    assert (dest2 / "a" / "b.txt").read_text(encoding="utf-8") == "x"


def test_single_segment_group_renders_flat(tmp_path: Path) -> None:
    root = tmp_path / "template"
    root.mkdir()
    (root / "src" / "{{ pkg }}").mkdir(parents=True)
    (root / "src" / "{{ pkg }}" / "Main.txt").write_text("x", encoding="utf-8")
    dest = tmp_path / "dest"
    render_template(root, dest, {"pkg": "single"})
    assert (dest / "single" / "Main.txt").read_text(encoding="utf-8") == "x"


def test_dest_not_empty(tmp_path: Path) -> None:
    root = tmp_path / "template"
    root.mkdir()
    (root / "src").mkdir()
    (root / "src" / "a.txt").write_text("x", encoding="utf-8")
    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "existing.txt").write_text("old", encoding="utf-8")
    with pytest.raises(DestinationNotEmptyException) as excinfo:
        render_template(root, dest, {})
    assert str(excinfo.value) == f"Целевая папка '{dest}' не пуста"


def test_colon_rejected(tmp_path: Path) -> None:
    root = tmp_path / "template"
    root.mkdir()
    (root / "src").mkdir()
    (root / "src" / "{{ name }}.txt").write_text("x", encoding="utf-8")
    dest = tmp_path / "dest"
    message = "Небезопасное имя 'bad:name.txt' из сегмента '{{ name }}.txt' ({{ name }}.txt)"
    with pytest.raises(TemplateRenderException, match=re.escape(message)):
        render_template(root, dest, {"name": "bad:name"})
    assert not dest.exists()


def test_os_error_wrapped_cross_platform(tmp_path: Path) -> None:
    blocker = tmp_path / "blocker.txt"
    blocker.write_text("block", encoding="utf-8")
    root = tmp_path / "template"
    root.mkdir()
    (root / "src").mkdir()
    (root / "src" / "a.txt").write_text("x", encoding="utf-8")
    dest = blocker / "sub"
    with pytest.raises(
        TemplateRenderException, match=re.escape(f"Не удалось создать папку {dest}")
    ):
        render_template(root, dest, {})


def test_malformed_template_syntax_wrapped(tmp_path: Path) -> None:
    root = tmp_path / "template"
    root.mkdir()
    (root / "src").mkdir()
    (root / "src" / "broken.txt").write_text("{% if x %}\n", encoding="utf-8")
    rel = Path("broken.txt")
    with pytest.raises(TemplateRenderException, match=re.escape(f"Ошибка рендеринга {rel}: ")):
        render_template(root, tmp_path / "dest", {})


def test_dest_inside_template_raises(tmp_path: Path) -> None:
    root = tmp_path / "template"
    root.mkdir()
    (root / "src").mkdir()
    (root / "src" / "a.txt").write_text("x", encoding="utf-8")
    dest = root / "newsub"
    message = f"Целевая папка '{dest}' находится внутри папки шаблона '{root}'"
    with pytest.raises(TemplateRenderException, match=re.escape(message)):
        render_template(root, dest, {})


def test_dest_equal_to_template_raises(template: Path) -> None:
    before = sorted(path.relative_to(template).as_posix() for path in template.rglob("*"))
    message = f"Целевая папка '{template}' находится внутри папки шаблона '{template}'"
    with pytest.raises(TemplateRenderException, match=re.escape(message)):
        render_template(template, template, {"service_name": "svc", "port": "8080"})
    after = sorted(path.relative_to(template).as_posix() for path in template.rglob("*"))
    assert after == before


class _FailsOnSecondRender:
    def __init__(self) -> None:
        self.calls: int = 0

    @override
    def __str__(self) -> str:
        self.calls += 1
        if self.calls > 1:
            raise UndefinedError("boom")
        return "svc"


def test_failed_render_leaves_no_partial_dest_and_retry_succeeds(tmp_path: Path) -> None:
    root = tmp_path / "template"
    root.mkdir()
    (root / "src").mkdir()
    (root / "src" / "a.txt").write_text("{{ value }}\n", encoding="utf-8")
    (root / "src" / "b.txt").write_text("{{ value }}\n", encoding="utf-8")
    dest = tmp_path / "dest"

    # An arbitrary object is outside the declared TemplateValues contract on
    # purpose: the renderer stringifies whatever value it gets.
    with pytest.raises(TemplateRenderException):
        render_template(root, dest, cast(TemplateValues, {"value": _FailsOnSecondRender()}))

    assert not dest.exists() or (dest.is_dir() and not any(dest.iterdir()))
    assert sorted(path.name for path in tmp_path.iterdir()) == ["template"]

    render_template(root, dest, {"value": "svc"})
    assert (dest / "a.txt").read_text(encoding="utf-8") == "svc\n"
    assert (dest / "b.txt").read_text(encoding="utf-8") == "svc\n"


def test_failed_render_keeps_existing_empty_dest_and_retry_succeeds(tmp_path: Path) -> None:
    root = tmp_path / "template"
    root.mkdir()
    (root / "src").mkdir()
    (root / "src" / "a.txt").write_text("{{ value }}\n", encoding="utf-8")
    (root / "src" / "b.txt").write_text("{{ value }}\n", encoding="utf-8")
    dest = tmp_path / "dest"
    dest.mkdir()

    with pytest.raises(TemplateRenderException):
        render_template(root, dest, cast(TemplateValues, {"value": _FailsOnSecondRender()}))

    assert dest.is_dir()
    assert not any(dest.iterdir())
    assert sorted(path.name for path in tmp_path.iterdir()) == ["dest", "template"]

    render_template(root, dest, {"value": "svc"})
    assert (dest / "a.txt").read_text(encoding="utf-8") == "svc\n"
    assert (dest / "b.txt").read_text(encoding="utf-8") == "svc\n"


def test_failed_render_removes_newly_created_ancestor_dirs(tmp_path: Path) -> None:
    root = tmp_path / "template"
    root.mkdir()
    (root / "src").mkdir()
    (root / "src" / "a.txt").write_text("{{ value }}\n", encoding="utf-8")
    (root / "src" / "b.txt").write_text("{{ value }}\n", encoding="utf-8")
    dest = tmp_path / "projects" / "nested" / "dest"

    with pytest.raises(TemplateRenderException):
        render_template(root, dest, cast(TemplateValues, {"value": _FailsOnSecondRender()}))

    assert sorted(path.name for path in tmp_path.iterdir()) == ["template"]


def test_failed_render_keeps_preexisting_ancestor_but_removes_created(tmp_path: Path) -> None:
    root = tmp_path / "template"
    root.mkdir()
    (root / "src").mkdir()
    (root / "src" / "a.txt").write_text("{{ value }}\n", encoding="utf-8")
    (root / "src" / "b.txt").write_text("{{ value }}\n", encoding="utf-8")
    projects = tmp_path / "projects"
    projects.mkdir()
    dest = projects / "nested" / "dest"

    with pytest.raises(TemplateRenderException):
        render_template(root, dest, cast(TemplateValues, {"value": _FailsOnSecondRender()}))

    assert projects.is_dir()
    assert sorted(path.name for path in projects.iterdir()) == []


@pytest.mark.parametrize("value", ["com//sample", "/com", "com/", "a/."])
def test_empty_parts_rejected(tmp_path: Path, value: str) -> None:
    root = tmp_path / "template"
    root.mkdir()
    (root / "src").mkdir()
    (root / "src" / "{{ pkg }}").write_text("x", encoding="utf-8")
    message = f"Небезопасное имя '{value}' из сегмента " + "'{{ pkg }}' ({{ pkg }})"
    with pytest.raises(TemplateRenderException, match=re.escape(message)):
        render_template(root, tmp_path / "dest", {"pkg": value})


def test_empty_render_rejected(tmp_path: Path) -> None:
    root = tmp_path / "template"
    root.mkdir()
    (root / "src").mkdir()
    (root / "src" / "{{ name }}").write_text("x", encoding="utf-8")
    message = "Небезопасное имя '' из сегмента '{{ name }}' ({{ name }})"
    with pytest.raises(TemplateRenderException, match=re.escape(message)):
        render_template(root, tmp_path / "dest", {"name": ""})


def test_render_parity_after_sandbox(tmp_path: Path) -> None:
    root = tmp_path / "template"
    (root / "src" / "{{ package }}").mkdir(parents=True)
    (root / "src" / "{{ package }}" / "readme.txt").write_text(
        "Hello {{ name | upper }}\n", encoding="utf-8"
    )
    dest = tmp_path / "dest"
    render_template(root, dest, {"package": "core", "name": "world"})
    assert (dest / "core").is_dir()
    assert (dest / "core" / "readme.txt").read_text(encoding="utf-8") == "Hello WORLD\n"


def test_sandbox_blocks_dangerous_expr(tmp_path: Path) -> None:
    root = tmp_path / "template"
    root.mkdir()
    (root / "src").mkdir()
    (root / "src" / "unsafe.txt").write_text("{{ ''.__class__ }}", encoding="utf-8")
    rel = Path("unsafe.txt")
    with pytest.raises(TemplateRenderException, match=re.escape(f"Ошибка рендеринга {rel}: ")):
        render_template(root, tmp_path / "dest", {})


def test_safe_filters_available_in_render(tmp_path: Path) -> None:
    root = tmp_path / "template"
    root.mkdir()
    (root / "src").mkdir()
    (root / "src" / "name.txt").write_text("{{ name | slugify }}\n", encoding="utf-8")
    dest = tmp_path / "dest"
    render_template(root, dest, {"name": "My.App v2!"})
    assert (dest / "name.txt").read_text(encoding="utf-8") == "my-app-v2\n"


def test_invalid_regex_in_template_wrapped(tmp_path: Path) -> None:
    root = tmp_path / "template"
    root.mkdir()
    (root / "src").mkdir()
    (root / "src" / "bad.txt").write_text("{{ name | regex_replace('(', 'x') }}", encoding="utf-8")
    rel = Path("bad.txt")
    with pytest.raises(TemplateRenderException, match=re.escape(f"Ошибка рендеринга {rel}: ")):
        render_template(root, tmp_path / "dest", {"name": "abc"})


def test_wrong_arity_filter_wrapped(tmp_path: Path) -> None:
    root = tmp_path / "template"
    root.mkdir()
    (root / "src").mkdir()
    (root / "src" / "bad.txt").write_text("{{ name | regex_replace('a') }}", encoding="utf-8")
    rel = Path("bad.txt")
    with pytest.raises(TemplateRenderException, match=re.escape(f"Ошибка рендеринга {rel}: ")):
        render_template(root, tmp_path / "dest", {"name": "abc"})


def test_renders_list_value_and_in_check(tmp_path: Path) -> None:
    root = tmp_path / "tpl"
    (root / "src").mkdir(parents=True)
    (root / "manifest.yml").write_text("meta:\n  name: t\n", encoding="utf-8")
    (root / "src" / "pom.xml").write_text(
        "{% if 'a' in services %}on{% endif %}|{{ services }}", encoding="utf-8"
    )
    out = render_template(root, tmp_path / "dest", {"services": ["a", "b"]})
    assert (out / "pom.xml").read_text(encoding="utf-8") == "on|['a', 'b']"


@pytest.fixture
def gated_template(tmp_path: Path) -> Path:
    root = tmp_path / "template"
    src = root / "src"
    src.mkdir(parents=True)
    (root / "manifest.yml").write_text("meta:\n  name: t\n", encoding="utf-8")
    (src / "always.txt").write_text("base={{ v }}", encoding="utf-8")
    mq = src / "mq"
    mq.mkdir()
    (mq / "jforge.yml").write_text("when: \"'rabbit' in services\"\n", encoding="utf-8")
    (mq / "Producer.java").write_text("producer={{ v }}", encoding="utf-8")
    (mq / "nested").mkdir()
    (mq / "nested" / "deep.txt").write_text("deep", encoding="utf-8")
    mixed = src / "mixed"
    mixed.mkdir()
    (mixed / "jforge.yml").write_text(
        "files:\n  gated.txt:\n    when: \"'rabbit' in services\"\n", encoding="utf-8"
    )
    (mixed / "gated.txt").write_text("gated", encoding="utf-8")
    (mixed / "free.txt").write_text("free", encoding="utf-8")
    return root


def test_gated_dir_skipped(gated_template: Path, tmp_path: Path) -> None:
    dest = tmp_path / "dest"
    render_template(gated_template, dest, {"v": "1", "services": ["other"]})
    assert (dest / "always.txt").read_text(encoding="utf-8") == "base=1"
    assert not (dest / "mq").exists()
    assert (dest / "mixed" / "free.txt").read_text(encoding="utf-8") == "free"
    assert not (dest / "mixed" / "gated.txt").exists()
    assert not list(dest.rglob("jforge.yml"))


def test_gated_dir_kept_when_condition_truthy(gated_template: Path, tmp_path: Path) -> None:
    dest = tmp_path / "dest"
    render_template(gated_template, dest, {"v": "1", "services": ["rabbit"]})
    assert (dest / "mq" / "Producer.java").read_text(encoding="utf-8") == "producer=1"
    assert (dest / "mq" / "nested" / "deep.txt").read_text(encoding="utf-8") == "deep"
    assert (dest / "mixed" / "gated.txt").read_text(encoding="utf-8") == "gated"
    assert not list(dest.rglob("jforge.yml"))


def test_dir_with_all_files_gated_out_vanishes(tmp_path: Path) -> None:
    root = tmp_path / "template"
    src = root / "src"
    src.mkdir(parents=True)
    (root / "manifest.yml").write_text("meta:\n  name: t\n", encoding="utf-8")
    solo = src / "solo"
    solo.mkdir()
    (solo / "jforge.yml").write_text(
        "files:\n  only.txt:\n    when: \"'rabbit' in services\"\n", encoding="utf-8"
    )
    (solo / "only.txt").write_text("x", encoding="utf-8")
    dest = tmp_path / "dest"
    render_template(root, dest, {"services": []})
    assert not (dest / "solo").exists()


def test_files_entry_missing_file_raises(tmp_path: Path) -> None:
    root = tmp_path / "template"
    src = root / "src"
    src.mkdir(parents=True)
    (root / "manifest.yml").write_text("meta:\n  name: t\n", encoding="utf-8")
    (src / "jforge.yml").write_text('files:\n  ghost.txt:\n    when: "true"\n', encoding="utf-8")
    dest = tmp_path / "dest"
    with pytest.raises(InvalidTemplateConfigException, match="ghost.txt"):
        render_template(root, dest, {})
    assert not dest.exists()


def test_child_config_not_evaluated_in_pruned_subtree(tmp_path: Path) -> None:
    root = tmp_path / "template"
    src = root / "src"
    parent = src / "parent"
    child = parent / "child"
    child.mkdir(parents=True)
    (root / "manifest.yml").write_text("meta:\n  name: t\n", encoding="utf-8")
    (parent / "jforge.yml").write_text("when: \"'rabbit' in services\"\n", encoding="utf-8")
    (child / "jforge.yml").write_text("::: not a mapping\n", encoding="utf-8")
    dest = tmp_path / "dest"
    render_template(root, dest, {"services": ["other"]})
    assert not (dest / "parent").exists()


def test_dir_gate_unknown_variable_raises(tmp_path: Path) -> None:
    root = tmp_path / "template"
    src = root / "src"
    src.mkdir(parents=True)
    (root / "manifest.yml").write_text("meta:\n  name: t\n", encoding="utf-8")
    (src / "jforge.yml").write_text("when: \"'x' in nosuch\"\n", encoding="utf-8")
    dest = tmp_path / "dest"
    with pytest.raises(InvalidTemplateConfigException, match="nosuch"):
        render_template(root, dest, {})
    assert not dest.exists()


def test_gate_in_placeholder_dir(tmp_path: Path) -> None:
    root = tmp_path / "template"
    pkg = root / "src" / "{{ service_name }}" / "mq"
    pkg.mkdir(parents=True)
    (root / "manifest.yml").write_text("meta:\n  name: t\n", encoding="utf-8")
    (pkg / "jforge.yml").write_text("when: \"'rabbit' in services\"\n", encoding="utf-8")
    (pkg / "Config.java").write_text("c={{ service_name }}", encoding="utf-8")
    dest = tmp_path / "dest"
    render_template(root, dest, {"service_name": "svc", "services": ["rabbit"]})
    assert (dest / "svc" / "mq" / "Config.java").read_text(encoding="utf-8") == "c=svc"
    assert not list(dest.rglob("jforge.yml"))
    dest_off = tmp_path / "dest_off"
    render_template(root, dest_off, {"service_name": "svc", "services": []})
    assert not (dest_off / "svc" / "mq").exists()
