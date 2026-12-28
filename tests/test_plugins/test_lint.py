from pathlib import Path

import pytest

from jforge.exceptions.plugins import PluginLintException
from jforge.plugins.lint import lint_plugin


def _write_plugin(tmp_path: Path, source: str) -> Path:
    plugin_path = tmp_path / "plugin.py"
    plugin_path.write_text(source, encoding="utf-8")
    return plugin_path


def test_clean_plugin_passes(tmp_path: Path) -> None:
    plugin_path = _write_plugin(
        tmp_path,
        "\n".join(
            [
                "import math",
                "import json",
                "",
                "",
                "def circle_area(radius):",
                "    return math.pi * radius ** 2",
                "",
                "",
                "def dumps(payload):",
                "    return json.dumps(payload)",
            ]
        ),
    )

    assert lint_plugin(plugin_path) is None


def test_bad_import_rejected(tmp_path: Path) -> None:
    plugin_path = _write_plugin(tmp_path, "import os\n")

    with pytest.raises(PluginLintException) as exc_info:
        lint_plugin(plugin_path)

    message = str(exc_info.value)
    assert "plugin.py:1:" in message
    assert "'os'" in message


def test_dunder_attribute_rejected(tmp_path: Path) -> None:
    plugin_path = _write_plugin(tmp_path, "x = {}\ny = x.__class__\n")

    with pytest.raises(PluginLintException) as exc_info:
        lint_plugin(plugin_path)

    message = str(exc_info.value)
    assert "plugin.py:2:" in message
    assert "'__class__'" in message


def test_dunder_string_constant_rejected(tmp_path: Path) -> None:
    plugin_path = _write_plugin(
        tmp_path,
        "obj = object()\nvalue = getattr(obj, '__class__')\n",
    )

    with pytest.raises(PluginLintException) as exc_info:
        lint_plugin(plugin_path)

    assert "'__class__'" in str(exc_info.value)


def test_eval_rejected(tmp_path: Path) -> None:
    plugin_path = _write_plugin(tmp_path, "result = eval('1 + 1')\n")

    with pytest.raises(PluginLintException) as exc_info:
        lint_plugin(plugin_path)

    assert "'eval'" in str(exc_info.value)


def test_relative_import_rejected(tmp_path: Path) -> None:
    plugin_path = _write_plugin(tmp_path, "from .helpers import helper\n")

    with pytest.raises(PluginLintException) as exc_info:
        lint_plugin(plugin_path)

    assert "относительный импорт" in str(exc_info.value)


def test_all_violations_reported(tmp_path: Path) -> None:
    plugin_path = _write_plugin(tmp_path, "import os\nresult = eval('1 + 1')\n")

    with pytest.raises(PluginLintException) as exc_info:
        lint_plugin(plugin_path)

    lines = str(exc_info.value).split("\n")
    assert len(lines) == 2
    assert "'os'" in lines[0]
    assert "'eval'" in lines[1]


def test_syntax_error_rejected(tmp_path: Path) -> None:
    plugin_path = _write_plugin(tmp_path, "def broken(:\n")

    with pytest.raises(PluginLintException) as exc_info:
        lint_plugin(plugin_path)

    assert "plugin.py" in str(exc_info.value)


def test_undecodable_file_rejected(tmp_path: Path) -> None:
    plugin_path = tmp_path / "plugin.py"
    plugin_path.write_bytes(b"value = '\xff\xfe'\n")

    with pytest.raises(PluginLintException) as exc_info:
        lint_plugin(plugin_path)

    message = str(exc_info.value)
    assert "plugin.py" in message
    assert "не читается" in message


def test_unreadable_file_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    plugin_path = tmp_path / "plugin.py"
    plugin_path.write_text("value = 1\n", encoding="utf-8")

    def refusing_read_text(self: Path, *args: object, **kwargs: object) -> str:
        raise PermissionError(13, "access denied")

    monkeypatch.setattr("pathlib.Path.read_text", refusing_read_text)

    # Non-decode read errors (permissions, missing file mid-run, ...) must
    # surface as lint failures, not raw OS errors.
    with pytest.raises(PluginLintException) as exc_info:
        lint_plugin(plugin_path)

    message = str(exc_info.value)
    assert "plugin.py" in message
    assert "не читается" in message
