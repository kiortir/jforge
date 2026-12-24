from jforge.template.filters import SAFE_FILTERS, regex_replace, slugify


def test_slugify_basic():
    assert slugify("My.App v2!") == "my-app-v2"


def test_regex_replace():
    assert regex_replace("a.b", r"\.", "/") == "a/b"


def test_safe_filters_registry():
    assert SAFE_FILTERS == {"slugify": slugify, "regex_replace": regex_replace}
