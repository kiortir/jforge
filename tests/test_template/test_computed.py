import pytest

from jforge.dto.template.manifest import TemplateVariable
from jforge.exceptions.template import ComputedCycleException, ComputedRenderException
from jforge.template.computed import resolve_computed


def test_computed_resolves_chain():
    specs = [
        TemplateVariable(name="group_id"),
        TemplateVariable(
            name="package_path",
            computed="{{ group_id | replace('.', '/') | lower }}",
        ),
    ]
    result = resolve_computed(specs, {"group_id": "a.b"})
    assert result == {"group_id": "a.b", "package_path": "a/b"}


def test_computed_of_computed():
    specs = [
        TemplateVariable(name="group_id"),
        TemplateVariable(name="group_path", computed="{{ group_id | replace('.', '/') }}"),
        TemplateVariable(name="package_path", computed="{{ group_path | lower }}"),
    ]
    result = resolve_computed(specs, {"group_id": "A.B"})
    assert result == {"group_id": "A.B", "group_path": "A/B", "package_path": "a/b"}


def test_computed_cycle_raises():
    specs = [
        TemplateVariable(name="a", computed="{{ b }}"),
        TemplateVariable(name="b", computed="{{ a }}"),
    ]
    with pytest.raises(ComputedCycleException) as exc_info:
        resolve_computed(specs, {})
    message = str(exc_info.value)
    assert "a" in message
    assert "b" in message


def test_computed_render_error_raises():
    specs = [
        TemplateVariable(name="group_id"),
        TemplateVariable(name="broken", computed="{{ group_id | missing_filter }}"),
    ]
    with pytest.raises(ComputedRenderException, match="Ошибка вычисления 'broken'"):
        resolve_computed(specs, {"group_id": "a.b"})


def test_computed_filter_wrong_arity_raises():
    specs = [
        TemplateVariable(name="artifact_id"),
        TemplateVariable(name="cleaned", computed="{{ artifact_id | regex_replace('a') }}"),
    ]
    with pytest.raises(ComputedRenderException, match="Ошибка вычисления 'cleaned'"):
        resolve_computed(specs, {"artifact_id": "abc"})


def test_computed_referencing_list_value():
    spec = TemplateVariable(name="note", computed="{{ services }}")
    assert resolve_computed([spec], {"services": ["a"]})["note"] == "['a']"
