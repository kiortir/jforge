import pytest

from jforge.dto.template.manifest import TemplateVariable
from jforge.exceptions.prompt import WhenExcludedVariablePresetException
from jforge.exceptions.template import WhenEvaluationException
from jforge.template.when import filter_when

MAVEN = dict(type="maven", artifact="g:a", repo="https://r", channel="release")


def test_truthy_when_keeps_spec():
    svc = TemplateVariable(
        name="required_services", kind="multiselect", options=["a"], default=["a"]
    )
    gated = TemplateVariable(name="v", when="'a' in required_services", **MAVEN)
    assert filter_when([svc, gated], {"required_services": ["a"]}) == [svc, gated]


def test_falsy_when_drops_spec():
    svc = TemplateVariable(
        name="required_services", kind="multiselect", options=["a"], default=[]
    )
    gated = TemplateVariable(name="v", when="'a' in required_services", **MAVEN)
    assert filter_when([svc, gated], {"required_services": []}) == [svc]


def test_spec_without_when_kept():
    plain = TemplateVariable(name="a")
    assert filter_when([plain], {}) == [plain]


def test_unknown_name_in_when_raises_domain_exception():
    gated = TemplateVariable(name="v", when="'a' in typo_services", **MAVEN)
    with pytest.raises(
        WhenEvaluationException, match="Ошибка вычисления условия when переменной 'v'"
    ):
        filter_when([gated], {})


def test_preset_on_excluded_variable_raises():
    gated = TemplateVariable(name="v", when="False", **MAVEN)
    with pytest.raises(
        WhenExcludedVariablePresetException, match="не задаётся через --set"
    ):
        filter_when([gated], {"v": "1.0.0"})
