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
    assert "Дублирующиеся имена переменных шаблона: a" in exc_info.value.errors()[0]["msg"]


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
    assert "Дублирующиеся имена переменных шаблона: b, a" in exc_info.value.errors()[0]["msg"]


def test_variable_optional_fields_default_to_none():
    variable = TemplateVariable(name="a")
    assert variable.prompt is None
    assert variable.default is None


def test_computed_variable_valid():
    manifest = TemplateManifest.model_validate(
        {
            "meta": {"name": "t"},
            "variables": [{"name": "ts", "computed": "plugins/now.py:compute"}],
        }
    )
    assert manifest.variables[0].computed == "plugins/now.py:compute"


def test_computed_with_prompt_rejected():
    with pytest.raises(ValidationError) as exc_info:
        TemplateManifest.model_validate(
            {
                "meta": {"name": "t"},
                "variables": [{"name": "ts", "computed": "p", "prompt": "TS?", "default": "x"}],
            }
        )
    assert "computed" in exc_info.value.errors()[0]["msg"]


def test_maven_requires_artifact_and_repo():
    with pytest.raises(ValidationError) as exc_info:
        TemplateManifest.model_validate(
            {"meta": {"name": "t"}, "variables": [{"name": "lib", "type": "maven"}]}
        )
    assert "artifact" in exc_info.value.errors()[0]["msg"]

    with pytest.raises(ValidationError) as exc_info:
        TemplateManifest.model_validate(
            {
                "meta": {"name": "t"},
                "variables": [{"name": "lib", "type": "maven", "artifact": "g:a:1.0"}],
            }
        )
    assert "repo" in exc_info.value.errors()[0]["msg"]

    manifest = TemplateManifest.model_validate(
        {
            "meta": {"name": "t"},
            "variables": [
                {
                    "name": "lib",
                    "type": "maven",
                    "artifact": "g:a:1.0",
                    "repo": "central",
                }
            ],
        }
    )
    assert manifest.variables[0].artifact == "g:a:1.0"
    assert manifest.variables[0].repo == "central"


def test_choice_requires_options_and_default_in_options():
    with pytest.raises(ValidationError) as exc_info:
        TemplateManifest.model_validate(
            {
                "meta": {"name": "t"},
                "variables": [{"name": "db", "kind": "choice", "prompt": "DB?"}],
            }
        )
    assert "options" in exc_info.value.errors()[0]["msg"]

    with pytest.raises(ValidationError) as exc_info:
        TemplateManifest.model_validate(
            {
                "meta": {"name": "t"},
                "variables": [
                    {
                        "name": "db",
                        "kind": "choice",
                        "prompt": "DB?",
                        "options": ["postgres", "mysql"],
                        "default": "sqlite",
                    }
                ],
            }
        )
    assert "default" in exc_info.value.errors()[0]["msg"]

    manifest = TemplateManifest.model_validate(
        {
            "meta": {"name": "t"},
            "variables": [
                {
                    "name": "db",
                    "kind": "choice",
                    "prompt": "DB?",
                    "options": ["postgres", "mysql"],
                    "default": "postgres",
                }
            ],
        }
    )
    assert manifest.variables[0].options == ["postgres", "mysql"]


def test_choice_templated_default_allowed():
    manifest = TemplateManifest.model_validate(
        {
            "meta": {"name": "t"},
            "variables": [
                {
                    "name": "db",
                    "kind": "choice",
                    "prompt": "DB?",
                    "options": ["postgres", "mysql"],
                    "default": "post{{ suffix }}",
                }
            ],
        }
    )
    assert manifest.variables[0].default == "post{{ suffix }}"


def test_confirm_default_must_be_true_or_false():
    for bad_default in ("True", "yes", "1"):
        with pytest.raises(ValidationError) as exc_info:
            TemplateManifest.model_validate(
                {
                    "meta": {"name": "t"},
                    "variables": [
                        {
                            "name": "cache",
                            "kind": "confirm",
                            "prompt": "Кэш?",
                            "default": bad_default,
                        }
                    ],
                }
            )
        assert "default" in exc_info.value.errors()[0]["msg"]

    manifest = TemplateManifest.model_validate(
        {
            "meta": {"name": "t"},
            "variables": [
                {"name": "cache", "kind": "confirm", "prompt": "Кэш?", "default": "true"},
                {"name": "verbose", "kind": "confirm", "prompt": "Лог?", "default": "false"},
            ],
        }
    )
    assert manifest.variables[0].default == "true"
    assert manifest.variables[1].default == "false"


def test_duplicate_names_still_rejected():
    with pytest.raises(ValidationError) as exc_info:
        TemplateManifest.model_validate(
            {
                "meta": {"name": "t"},
                "variables": [
                    {"name": "a", "kind": "text"},
                    {"name": "a", "computed": "plugins/p.py:compute"},
                ],
            }
        )
    assert "Дублирующиеся имена переменных шаблона: a" in exc_info.value.errors()[0]["msg"]


def test_plugin_path_rejects_absolute_and_dotdot():
    with pytest.raises(ValidationError) as exc_info:
        TemplateManifest.model_validate(
            {"meta": {"name": "t"}, "plugins": [{"path": "/abs/plugin.py"}]}
        )
    assert "относительным" in exc_info.value.errors()[0]["msg"]

    with pytest.raises(ValidationError) as exc_info:
        TemplateManifest.model_validate(
            {"meta": {"name": "t"}, "plugins": [{"path": "C:/abs/plugin.py"}]}
        )
    assert "относительным" in exc_info.value.errors()[0]["msg"]

    for dotdot_path in ("../outside/plugin.py", "hooks/../plugin.py"):
        with pytest.raises(ValidationError) as exc_info:
            TemplateManifest.model_validate(
                {"meta": {"name": "t"}, "plugins": [{"path": dotdot_path}]}
            )
        assert ".." in exc_info.value.errors()[0]["msg"]

    manifest = TemplateManifest.model_validate(
        {
            "meta": {"name": "t"},
            "plugins": [
                {
                    "path": "plugins/compute.py",
                    "entrypoints": ["compute"],
                    "capabilities": ["network"],
                }
            ],
        }
    )
    plugin = manifest.plugins[0]
    assert plugin.path == "plugins/compute.py"
    assert plugin.entrypoints == ["compute"]
    assert plugin.capabilities == ["network"]


def test_channel_requires_type():
    with pytest.raises(ValidationError) as exc_info:
        TemplateManifest.model_validate(
            {"meta": {"name": "t"}, "variables": [{"name": "lib", "channel": "latest"}]}
        )
    assert "channel" in exc_info.value.errors()[0]["msg"]

    manifest = TemplateManifest.model_validate(
        {
            "meta": {"name": "t"},
            "variables": [
                {
                    "name": "lib",
                    "type": "maven",
                    "artifact": "g:a:1.0",
                    "repo": "central",
                    "channel": "snapshot",
                }
            ],
        }
    )
    assert manifest.variables[0].channel == "snapshot"


def test_manifest_exceptions_have_russian_messages():
    from pathlib import Path

    from jforge.exceptions.manifest import (
        IllegalManifestExtensionException,
        InvalidManifestException,
        NoManifestException,
    )

    assert "manifest" in str(NoManifestException())
    assert ".yml" in str(IllegalManifestExtensionException())
    assert "manifest.yml" in str(InvalidManifestException(Path("manifest.yml")))


def test_multiselect_requires_options():
    with pytest.raises(ValidationError, match="должна иметь непустой список options"):
        TemplateVariable(name="s", kind="multiselect")


def test_multiselect_default_must_be_list_from_options():
    with pytest.raises(ValidationError, match="значение default должно быть списком из options"):
        TemplateVariable(name="s", kind="multiselect", options=["a"], default="a")
    with pytest.raises(ValidationError, match="значение default должно быть списком из options"):
        TemplateVariable(name="s", kind="multiselect", options=["a"], default=["a", "x"])


def test_multiselect_valid_default():
    v = TemplateVariable(name="s", kind="multiselect", options=["a", "b"], default=["b"])
    assert v.default == ["b"]


def test_when_requires_type():
    with pytest.raises(ValidationError, match="Поле when допустимо только вместе с type"):
        TemplateVariable(name="v", when="'x' in required")


def test_list_default_rejected_for_non_multiselect_kinds():
    with pytest.raises(
        ValidationError, match="Список default допустим только для kind=multiselect"
    ):
        TemplateVariable(name="s", kind="text", default=["a", "b"])
    with pytest.raises(
        ValidationError, match="Список default допустим только для kind=multiselect"
    ):
        TemplateVariable(name="s", default=["a"])
