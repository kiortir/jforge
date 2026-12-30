"""Unit tests for the typed-variable resolver registry."""

import importlib.metadata as metadata
from collections.abc import Sequence

import pytest

from jforge.dto.template.manifest import TemplateVariable
from jforge.exceptions.resolvers import ResolverNotInstalledException
from jforge.template.maven import MavenResolver
from jforge.template.resolvers import resolve_typed
from jforge.template.types import TemplateValues


class FakeJsonResolver:
    """Fake resolver for the ``httpx-json`` type; result encodes group size."""

    name = "httpx-json"

    def resolve(self, specs: Sequence[TemplateVariable], values: TemplateValues) -> TemplateValues:
        return {**values, **{spec.name: f"json:{spec.name}:{len(specs)}" for spec in specs}}


class FakeXmlResolver:
    """Fake resolver for the ``httpx-xml`` type."""

    name = "httpx-xml"

    def resolve(self, specs: Sequence[TemplateVariable], values: TemplateValues) -> TemplateValues:
        return {**values, **{spec.name: f"xml:{spec.name}:{len(specs)}" for spec in specs}}


def _ep(name: str, value: str) -> metadata.EntryPoint:
    return metadata.EntryPoint(name=name, value=value, group="jforge.resolvers")


_JSON_EP = _ep("httpx-json", "tests.test_template.test_resolvers:FakeJsonResolver")
_XML_EP = _ep("httpx-xml", "tests.test_template.test_resolvers:FakeXmlResolver")


def test_no_typed_specs_passthrough() -> None:
    assert resolve_typed([], {"a": "1"}) == {"a": "1"}


def test_dispatches_by_type() -> None:
    specs = [
        TemplateVariable(name="j", type="httpx-json", repo="https://x"),
        TemplateVariable(name="x", type="httpx-xml", repo="https://x"),
        TemplateVariable(name="plain", default="d"),
    ]
    resolved = resolve_typed(specs, {}, eps=[_JSON_EP, _XML_EP])
    assert resolved == {"j": "json:j:1", "x": "xml:x:1"}


def test_groups_pending_specs_per_type() -> None:
    specs = [
        TemplateVariable(name="a", type="httpx-json", repo="https://x"),
        TemplateVariable(name="b", type="httpx-json", repo="https://x"),
    ]
    resolved = resolve_typed(specs, {}, eps=[_JSON_EP])
    assert resolved == {"a": "json:a:2", "b": "json:b:2"}


def test_missing_resolver_raises_with_install_hint() -> None:
    specs = [TemplateVariable(name="v", type="httpx-xml", repo="https://x")]
    with pytest.raises(ResolverNotInstalledException, match="jforge-resolver-httpx-xml"):
        _ = resolve_typed(specs, {}, eps=[_JSON_EP])


def test_preset_skips_resolver_lookup() -> None:
    specs = [TemplateVariable(name="v", type="maven", artifact="g:a", repo="https://r")]
    assert resolve_typed(specs, {"v": "1.0"}, eps=[]) == {"v": "1.0"}


def test_maven_resolver_registered_as_entry_point() -> None:
    names = {ep.name for ep in metadata.entry_points(group="jforge.resolvers")}
    assert "maven" in names


def test_maven_entry_point_loads_resolver() -> None:
    eps = metadata.entry_points(group="jforge.resolvers")
    maven_eps = [ep for ep in eps if ep.name == "maven"]
    assert len(maven_eps) == 1
    loaded = maven_eps[0].load()
    resolver = loaded() if isinstance(loaded, type) else loaded
    assert isinstance(resolver, MavenResolver)
    assert resolver.name == "maven"


def test_maven_resolver_keeps_presets_without_fetch() -> None:
    spec = TemplateVariable(
        name="v", type="maven", artifact="g:a", repo="https://r", channel="release"
    )
    resolved = MavenResolver().resolve([spec], {"v": "9.9.9"})
    assert resolved == {"v": "9.9.9"}
