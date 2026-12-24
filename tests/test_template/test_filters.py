import re

import pytest

from jforge.exceptions.template import TemplateRenderException
from jforge.template.filters import SAFE_FILTERS, regex_replace, slugify


def test_slugify_basic():
    assert slugify("My.App v2!") == "my-app-v2"


def test_regex_replace():
    assert regex_replace("a.b", r"\.", "/") == "a/b"


def test_safe_filters_registry():
    assert SAFE_FILTERS == {"slugify": slugify, "regex_replace": regex_replace}


@pytest.mark.parametrize("value", ["!!!", "привет"])
def test_slugify_reducing_to_empty(value):
    assert slugify(value) == ""


def test_regex_replace_invalid_pattern_raises_domain_exception():
    with pytest.raises(TemplateRenderException, match="Некорректное регулярное выражение"):
        regex_replace("abc", "(", "x")
