from pathlib import Path

import pytest

from jforge.exceptions.manifest import InvalidManifestException
from jforge.template.template import ProjectTemplate


def _write_template(tmp_path: Path, manifest_text: str) -> Path:
    root = tmp_path / "template"
    root.mkdir()
    (root / "manifest.yml").write_text(manifest_text, encoding="utf-8")
    return root


def test_duplicate_variable_names_included_in_manifest_error(tmp_path: Path) -> None:
    root = _write_template(
        tmp_path,
        "meta:\n  name: t\nvariables:\n  - name: a\n  - name: a\n",
    )
    with pytest.raises(InvalidManifestException) as excinfo:
        _ = ProjectTemplate(root).manifest
    message = str(excinfo.value)
    assert "Некорректный файл манифеста" in message
    assert "Дублирующиеся имена переменных шаблона" in message


def test_non_string_field_is_named_in_manifest_error(tmp_path: Path) -> None:
    root = _write_template(
        tmp_path,
        "meta:\n  name: t\nvariables:\n  - name: a\n    default: 123\n",
    )
    with pytest.raises(InvalidManifestException) as excinfo:
        _ = ProjectTemplate(root).manifest
    message = str(excinfo.value)
    assert "variables" in message
    assert "default" in message


def test_binary_manifest_raises_invalid_manifest(tmp_path: Path) -> None:
    root = tmp_path / "template"
    root.mkdir()
    (root / "manifest.yml").write_bytes(b"\xff\xfe\x00\x80")
    with pytest.raises(InvalidManifestException) as excinfo:
        _ = ProjectTemplate(root).manifest
    assert "Некорректный файл манифеста" in str(excinfo.value)
