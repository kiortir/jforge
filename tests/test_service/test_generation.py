from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import pytest

from jforge.config.local_config import LocalConfigManager
from jforge.dto.config.repository import GitRepositoryMeta, LocalRepositoryMeta
from jforge.dto.template.manifest import TemplateVariable
from jforge.exceptions.prompt import WhenExcludedVariablePresetException
from jforge.exceptions.template import (
    ComputedCycleException,
    DestinationInsideTemplateSourceException,
    DestinationNotEmptyException,
    InvalidTemplateSourceException,
)
from jforge.service.generation import GenerationService
from jforge.service.repository_manager import RepositoryManager
from jforge.template.template import ProjectTemplate


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "jforge.config.local_config.user_data_dir", lambda _: str(tmp_path / "data")
    )
    return GenerationService(RepositoryManager(LocalConfigManager()))


def test_resolve_local_folder(service, tmp_path):
    folder = tmp_path / "tpl"
    folder.mkdir()
    meta = service.resolve_template_meta(str(folder))
    assert isinstance(meta, LocalRepositoryMeta)
    assert meta.path == Path(str(folder))


@pytest.mark.parametrize(
    "url",
    [
        "https://host/repo.git",
        "http://host/repo.git",
        "ssh://host/repo.git",
        "git://host/repo.git",
        "git@host:user/repo.git",
        "user@host:repo.git",
    ],
)
def test_resolve_git_url_forms(service, url):
    meta = service.resolve_template_meta(url)
    assert isinstance(meta, GitRepositoryMeta)
    assert meta.url == url
    assert meta.branch is None


def test_resolve_local_folder_uses_deterministic_id(service, tmp_path):
    folder = tmp_path / "tpl"
    folder.mkdir()
    meta = service.resolve_template_meta(str(folder))
    expected = uuid5(NAMESPACE_URL, str(folder.resolve()))
    assert meta.id == expected
    assert service.resolve_template_meta(str(folder)).id == expected


def test_resolve_git_url_uses_deterministic_id(service):
    url = "https://host/repo.git"
    meta = service.resolve_template_meta(url)
    expected = uuid5(NAMESPACE_URL, url)
    assert meta.id == expected
    assert service.resolve_template_meta(url).id == expected


def test_get_registered_round_trip(service, tmp_path):
    meta = LocalRepositoryMeta(path=tmp_path / "tpl")
    service.repository_manager.add(meta)
    assert service.get_registered() == (meta,)


def test_resolve_dir_check_precedes_url_check(service, tmp_path, monkeypatch):
    folder = tmp_path / "existing-dir"
    folder.mkdir()
    monkeypatch.setattr("jforge.service.generation._looks_like_git_url", lambda _: True)
    meta = service.resolve_template_meta(str(folder))
    assert isinstance(meta, LocalRepositoryMeta)
    assert meta.path == Path(str(folder))


def test_resolve_invalid_raises(service, tmp_path):
    with pytest.raises(InvalidTemplateSourceException):
        service.resolve_template_meta(str(tmp_path / "missing"))


def test_get_variable_specs(service, tmp_path):
    root = tmp_path / "tpl"
    root.mkdir()
    (root / "manifest.yml").write_text(
        "meta:\n  name: t\nvariables:\n  - name: a\n    default: x\n", encoding="utf-8"
    )
    assert service.get_variable_specs(ProjectTemplate(root)) == [
        TemplateVariable(name="a", default="x")
    ]


def test_resolve_values_merges_computed(service):
    specs = [
        TemplateVariable(name="group_id"),
        TemplateVariable(
            name="group_path", computed="group/{{ group_id | replace('.', '/') }}"
        ),
    ]
    resolved = service.resolve_values(specs, {"group_id": "a.b"})
    assert resolved == {"group_id": "a.b", "group_path": "group/a/b"}


def test_resolve_values_pins_maven_without_fetch(service):
    specs = [
        TemplateVariable(
            name="spring_web",
            type="maven",
            artifact="org.springframework:spring-web",
            repo="https://example.invalid/m2",
            channel="release",
        ),
    ]
    resolved = service.resolve_values(specs, {"spring_web": "1.2.3"})
    assert resolved == {"spring_web": "1.2.3"}


def test_resolve_values_propagates_computed_cycle(service):
    specs = [
        TemplateVariable(name="a", computed="{{ b }}"),
        TemplateVariable(name="b", computed="{{ a }}"),
    ]
    with pytest.raises(ComputedCycleException):
        service.resolve_values(specs, {})


def test_generate_renders(service, tmp_path):
    root = tmp_path / "tpl"
    root.mkdir()
    (root / "src").mkdir()
    (root / "src" / "hi.txt").write_text("Hello {{ name }}\n", encoding="utf-8")
    dest = tmp_path / "dest"
    assert service.generate(root, {"name": "world"}, dest) == dest
    assert (dest / "hi.txt").read_text(encoding="utf-8") == "Hello world\n"


def test_ensure_dest_inside_source_raises(service, tmp_path):
    root = tmp_path / "tpl"
    root.mkdir()
    meta = LocalRepositoryMeta(path=root)
    dest = root / "generated"
    with pytest.raises(DestinationInsideTemplateSourceException) as excinfo:
        service.ensure_dest_not_in_source(meta, dest)
    message = str(excinfo.value)
    assert str(dest) in message
    assert str(root) in message


def test_ensure_dest_equal_to_source_raises(service, tmp_path):
    root = tmp_path / "tpl"
    root.mkdir()
    meta = LocalRepositoryMeta(path=root)
    with pytest.raises(DestinationInsideTemplateSourceException):
        service.ensure_dest_not_in_source(meta, root)


def test_ensure_dest_inside_source_via_dotdot_raises(service, tmp_path):
    root = tmp_path / "tpl"
    root.mkdir()
    meta = LocalRepositoryMeta(path=root)
    with pytest.raises(DestinationInsideTemplateSourceException):
        service.ensure_dest_not_in_source(meta, root / "other" / ".." / "sub")


def test_ensure_dest_outside_source_allowed(service, tmp_path):
    root = tmp_path / "tpl"
    root.mkdir()
    meta = LocalRepositoryMeta(path=root)
    service.ensure_dest_not_in_source(meta, tmp_path / "dest")
    service.ensure_dest_not_in_source(meta, tmp_path / "tpl-other")


def test_ensure_dest_guard_skips_git_meta(service, tmp_path):
    meta = GitRepositoryMeta(url="https://host/repo.git")
    service.ensure_dest_not_in_source(meta, tmp_path / "dest")


def test_generate_non_empty_dest_raises(service, tmp_path):
    root = tmp_path / "tpl"
    root.mkdir()
    (root / "src").mkdir()
    (root / "src" / "hi.txt").write_text("x", encoding="utf-8")
    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "old.txt").write_text("old", encoding="utf-8")
    with pytest.raises(DestinationNotEmptyException):
        service.generate(root, {}, dest)


def _gated_spec(selected):
    svc = TemplateVariable(
        name="required_services", kind="multiselect", options=["a"], default=selected
    )
    gated = TemplateVariable(
        name="v",
        type="maven",
        artifact="g:a",
        repo="https://r",
        channel="release",
        when="'a' in required_services",
    )
    return [svc, gated]


def test_resolve_values_when_excluded_skips_maven(service):
    values = service.resolve_values(_gated_spec([]), {"required_services": []})
    assert values == {"required_services": []}


def test_resolve_values_preset_on_when_excluded_raises(service):
    with pytest.raises(WhenExcludedVariablePresetException):
        service.resolve_values(_gated_spec([]), {"v": "1.0.0", "required_services": []})


def test_resolve_values_when_included_keeps_pinned_value(service):
    values = service.resolve_values(
        _gated_spec(["a"]), {"v": "9.9.9", "required_services": ["a"]}
    )
    assert values["v"] == "9.9.9"
