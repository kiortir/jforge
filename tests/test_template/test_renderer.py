import sys

import pytest

from jforge.exceptions.template import DestinationNotEmptyException, TemplateRenderException
from jforge.template.renderer import render_template


@pytest.fixture
def template(tmp_path):
    root = tmp_path / "template"
    (root / "{{ service_name }}").mkdir(parents=True)
    (root / "manifest.yml").write_text("meta:\n  name: t\n", encoding="utf-8")
    (root / "{{ service_name }}" / "{{ service_name }}.py").write_text(
        "print('{{ service_name }} port={{ port }}')\n", encoding="utf-8"
    )
    (root / "{{ service_name }}" / "nested").mkdir()
    (root / "{{ service_name }}" / "nested" / "manifest.yml").write_text(
        "meta:\n  name: nested\n", encoding="utf-8"
    )
    (root / "{{ service_name }}" / "blob.bin").write_bytes(b"\x00\xff{{ service_name }}")
    return root


def test_renders_names_and_content(template, tmp_path):
    dest = tmp_path / "dest"
    render_template(template, dest, {"service_name": "svc", "port": "8080"})
    assert (dest / "svc" / "svc.py").read_text(encoding="utf-8") == "print('svc port=8080')\n"


def test_root_manifest_excluded_nested_kept(template, tmp_path):
    dest = tmp_path / "dest"
    render_template(template, dest, {"service_name": "svc", "port": "8080"})
    assert not (dest / "manifest.yml").exists()
    assert (dest / "svc" / "nested" / "manifest.yml").exists()


def test_binary_passthrough(template, tmp_path):
    dest = tmp_path / "dest"
    render_template(template, dest, {"service_name": "svc", "port": "8080"})
    assert (dest / "svc" / "blob.bin").read_bytes() == b"\x00\xff{{ service_name }}"


def test_undefined_variable_raises(template, tmp_path):
    with pytest.raises(TemplateRenderException):
        render_template(template, tmp_path / "dest", {"service_name": "svc"})


def test_unsafe_segment_parent_ref(tmp_path):
    root = tmp_path / "template"
    root.mkdir()
    (root / "{{ name }}.txt").write_text("x", encoding="utf-8")
    with pytest.raises(TemplateRenderException):
        render_template(root, tmp_path / "dest", {"name": "../evil"})


def test_unsafe_segment_separator(tmp_path):
    root = tmp_path / "template"
    root.mkdir()
    (root / "{{ name }}.txt").write_text("x", encoding="utf-8")
    with pytest.raises(TemplateRenderException):
        render_template(root, tmp_path / "dest", {"name": "a/b"})


def test_dest_not_empty(tmp_path):
    root = tmp_path / "template"
    root.mkdir()
    (root / "a.txt").write_text("x", encoding="utf-8")
    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "existing.txt").write_text("old", encoding="utf-8")
    with pytest.raises(DestinationNotEmptyException):
        render_template(root, dest, {})


@pytest.mark.skipif(sys.platform != "win32", reason="нелегальное имя файла только на Windows")
def test_os_error_wrapped(template, tmp_path):
    with pytest.raises(TemplateRenderException):
        render_template(template, tmp_path / "dest", {"service_name": "bad:name", "port": "1"})
