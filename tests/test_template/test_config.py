from pathlib import Path

import pytest

from jforge.exceptions.template import InvalidTemplateConfigException
from jforge.template.config import CONFIG_NAME, evaluate_when, load_dir_config


def write_config(directory: Path, text: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    config = directory / CONFIG_NAME
    config.write_text(text, encoding="utf-8")
    return config


def test_missing_config_returns_none(tmp_path: Path) -> None:
    assert load_dir_config(tmp_path) is None


def test_when_only_parsed(tmp_path: Path) -> None:
    write_config(tmp_path, "when: \"'rabbit' in services\"\n")
    gate = load_dir_config(tmp_path)
    assert gate is not None
    assert gate.when == "'rabbit' in services"
    assert gate.files == {}


def test_when_and_files_parsed(tmp_path: Path) -> None:
    write_config(
        tmp_path,
        "when: \"'rabbit' in services\"\n"
        "files:\n"
        "  Producer.java:\n"
        "    when: \"'rabbit' in services\"\n",
    )
    gate = load_dir_config(tmp_path)
    assert gate is not None
    assert gate.when == "'rabbit' in services"
    assert gate.files["Producer.java"].when == "'rabbit' in services"


def test_files_only_parsed(tmp_path: Path) -> None:
    write_config(tmp_path, "files:\n  Gated.java:\n    when: \"flag\"\n")
    gate = load_dir_config(tmp_path)
    assert gate is not None
    assert gate.when is None
    assert gate.files["Gated.java"].when == "flag"


def test_bad_yaml_raises(tmp_path: Path) -> None:
    config = write_config(tmp_path, "when: [unclosed\n")
    with pytest.raises(InvalidTemplateConfigException) as excinfo:
        load_dir_config(tmp_path)
    assert str(config) in str(excinfo.value)


def test_empty_config_raises(tmp_path: Path) -> None:
    write_config(tmp_path, "")
    with pytest.raises(InvalidTemplateConfigException):
        load_dir_config(tmp_path)


def test_empty_mapping_raises(tmp_path: Path) -> None:
    write_config(tmp_path, "{}\n")
    with pytest.raises(InvalidTemplateConfigException, match="ни одной директивы"):
        load_dir_config(tmp_path)


def test_non_mapping_root_raises(tmp_path: Path) -> None:
    write_config(tmp_path, "- a\n- b\n")
    with pytest.raises(InvalidTemplateConfigException, match="отображение"):
        load_dir_config(tmp_path)


def test_non_string_root_key_raises(tmp_path: Path) -> None:
    write_config(tmp_path, "1: x\n")
    with pytest.raises(InvalidTemplateConfigException, match="строк"):
        load_dir_config(tmp_path)


def test_unknown_top_level_key_raises(tmp_path: Path) -> None:
    write_config(tmp_path, "when: \"true\"\noops: 1\n")
    with pytest.raises(InvalidTemplateConfigException, match="oops"):
        load_dir_config(tmp_path)


def test_when_must_be_string(tmp_path: Path) -> None:
    write_config(tmp_path, "when: 42\n")
    with pytest.raises(InvalidTemplateConfigException):
        load_dir_config(tmp_path)


def test_files_must_be_mapping(tmp_path: Path) -> None:
    write_config(tmp_path, "files:\n  - a.txt\n")
    with pytest.raises(InvalidTemplateConfigException, match="отображение"):
        load_dir_config(tmp_path)


def test_empty_files_raises(tmp_path: Path) -> None:
    write_config(tmp_path, "files: {}\n")
    with pytest.raises(InvalidTemplateConfigException):
        load_dir_config(tmp_path)


def test_file_entry_unknown_key_raises(tmp_path: Path) -> None:
    write_config(tmp_path, "files:\n  A.java:\n    when: \"flag\"\n    skip: true\n")
    with pytest.raises(InvalidTemplateConfigException, match="skip"):
        load_dir_config(tmp_path)


def test_file_entry_requires_when(tmp_path: Path) -> None:
    write_config(tmp_path, "files:\n  A.java: {}\n")
    with pytest.raises(InvalidTemplateConfigException, match="A.java"):
        load_dir_config(tmp_path)


def test_file_when_must_be_string(tmp_path: Path) -> None:
    write_config(tmp_path, "files:\n  A.java:\n    when: 1\n")
    with pytest.raises(InvalidTemplateConfigException):
        load_dir_config(tmp_path)


def test_non_string_file_key_raises(tmp_path: Path) -> None:
    write_config(tmp_path, "files:\n  2:\n    when: \"flag\"\n")
    with pytest.raises(InvalidTemplateConfigException, match="строк"):
        load_dir_config(tmp_path)


def test_evaluate_when_truthy_and_falsy() -> None:
    values = {"services": ["rabbit"], "flag": "", "enabled": "yes"}
    assert evaluate_when("'rabbit' in services", Path("jforge.yml"), values) is True
    assert evaluate_when("'redis' in services", Path("jforge.yml"), values) is False
    assert evaluate_when("flag", Path("jforge.yml"), values) is False
    assert evaluate_when("enabled", Path("jforge.yml"), values) is True


def test_evaluate_when_unknown_variable_raises(tmp_path: Path) -> None:
    config = tmp_path / "jforge.yml"
    with pytest.raises(InvalidTemplateConfigException, match="nosuch"):
        evaluate_when("'x' in nosuch", config, {"services": []})
