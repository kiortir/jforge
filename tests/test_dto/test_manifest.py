import pytest
from pydantic import ValidationError

from jforge.dto.template.manifest import TemplateManifest, TemplateVariable


def test_manifest_without_variables_is_valid():
    manifest = TemplateManifest.model_validate({"meta": {"name": "t"}})
    assert manifest.variables == []


def test_variables_and_description_parsed():
    data = {
        "meta": {"name": "t", "description": "d"},
        "variables": [{"name": "a", "prompt": "A?", "default": "x"}],
    }
    manifest = TemplateManifest.model_validate(data)
    assert manifest.meta.description == "d"
    assert manifest.variables[0] == TemplateVariable(name="a", prompt="A?", default="x")


def test_duplicate_variable_names_rejected():
    with pytest.raises(ValidationError) as exc_info:
        TemplateManifest.model_validate(
            {"meta": {"name": "t"}, "variables": [{"name": "a"}, {"name": "a"}]}
        )
    assert (
        "Дублирующиеся имена переменных шаблона: a"
        in exc_info.value.errors()[0]["msg"]
    )


def test_duplicate_variable_names_reported_in_first_appearance_order():
    with pytest.raises(ValidationError) as exc_info:
        TemplateManifest.model_validate(
            {
                "meta": {"name": "t"},
                "variables": [
                    {"name": "b"},
                    {"name": "b"},
                    {"name": "a"},
                    {"name": "a"},
                ],
            }
        )
    assert (
        "Дублирующиеся имена переменных шаблона: b, a"
        in exc_info.value.errors()[0]["msg"]
    )


def test_variable_optional_fields_default_to_none():
    variable = TemplateVariable(name="a")
    assert variable.prompt is None
    assert variable.default is None


def test_manifest_exceptions_have_russian_messages():
    from jforge.exceptions.manifest import (
        IllegalManifestExtension,
        InvalidManifestException,
        NoManifestException,
    )
    from pathlib import Path

    assert "manifest" in str(NoManifestException())
    assert ".yml" in str(IllegalManifestExtension())
    assert "manifest.yml" in str(InvalidManifestException(Path("manifest.yml")))
