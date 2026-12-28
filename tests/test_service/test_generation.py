from pathlib import Path

import pytest

from jforge.dto.config.repository import GitRepositoryMeta
from jforge.dto.template.manifest import TemplateVariable
from jforge.exceptions.prompt import WhenExcludedVariablePresetException
from jforge.exceptions.template import (
    ComputedCycleException,
    DestinationNotEmptyException,
    InvalidTemplateSourceException,
)
from jforge.service.cache import git_cache_id
from jforge.service.generation import GenerationService
from jforge.template.template import ProjectTemplate


@pytest.fixture
def service() -> GenerationService:
    return GenerationService()


@pytest.mark.parametrize(
    ("arg", "url", "branch"),
    [
        ("https://host/repo.git", "https://host/repo.git", None),
        ("git@host:user/repo.git", "git@host:user/repo.git", None),
        ("user@host:repo.git", "user@host:repo.git", None),
        ("https://host/repo.git#dev", "https://host/repo.git", "dev"),
        ("https://host/repo.git#feature/x", "https://host/repo.git", "feature/x"),
    ],
)
def test_resolve_git_url_and_branch(
    service: GenerationService, arg: str, url: str, branch: str | None
) -> None:
    meta = service.resolve_template_meta(arg)
    assert isinstance(meta, GitRepositoryMeta)
    assert meta.url == url and meta.branch == branch
    assert meta.id == git_cache_id(url, branch)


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
def test_resolve_git_url_forms(service: GenerationService, url: str) -> None:
    meta = service.resolve_template_meta(url)
    assert isinstance(meta, GitRepositoryMeta)
    assert meta.url == url
    assert meta.branch is None


def test_resolve_rejects_existing_folder(service: GenerationService, tmp_path: Path) -> None:
    folder = tmp_path / "tpl"
    folder.mkdir()
    with pytest.raises(InvalidTemplateSourceException):
        _ = service.resolve_template_meta(str(folder))


def test_resolve_empty_branch_raises(service: GenerationService) -> None:
    with pytest.raises(InvalidTemplateSourceException):
        _ = service.resolve_template_meta("https://host/repo.git#")


def test_resolve_non_url_raises(service: GenerationService) -> None:
    with pytest.raises(InvalidTemplateSourceException):
        _ = service.resolve_template_meta("not-a-url")


def test_resolve_invalid_raises(service: GenerationService, tmp_path: Path) -> None:
    with pytest.raises(InvalidTemplateSourceException):
        _ = service.resolve_template_meta(str(tmp_path / "missing"))


def test_get_variable_specs(service: GenerationService, tmp_path: Path) -> None:
    root = tmp_path / "tpl"
    root.mkdir()
    _ = (root / "manifest.yml").write_text(
        "meta:\n  name: t\nvariables:\n  - name: a\n    default: x\n", encoding="utf-8"
    )
    assert service.get_variable_specs(ProjectTemplate(root)) == [
        TemplateVariable(name="a", default="x")
    ]


def test_resolve_values_merges_computed(service: GenerationService) -> None:
    specs = [
        TemplateVariable(name="group_id"),
        TemplateVariable(name="group_path", computed="group/{{ group_id | replace('.', '/') }}"),
    ]
    resolved = service.resolve_values(specs, {"group_id": "a.b"})
    assert resolved == {"group_id": "a.b", "group_path": "group/a/b"}


def test_resolve_values_pins_maven_without_fetch(service: GenerationService) -> None:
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


def test_resolve_values_propagates_computed_cycle(service: GenerationService) -> None:
    specs = [
        TemplateVariable(name="a", computed="{{ b }}"),
        TemplateVariable(name="b", computed="{{ a }}"),
    ]
    with pytest.raises(ComputedCycleException):
        _ = service.resolve_values(specs, {})


def test_generate_renders(service: GenerationService, tmp_path: Path) -> None:
    root = tmp_path / "tpl"
    root.mkdir()
    (root / "src").mkdir()
    _ = (root / "src" / "hi.txt").write_text("Hello {{ name }}\n", encoding="utf-8")
    dest = tmp_path / "dest"
    assert service.generate(root, {"name": "world"}, dest) == dest
    assert (dest / "hi.txt").read_text(encoding="utf-8") == "Hello world\n"


def test_generate_non_empty_dest_raises(service: GenerationService, tmp_path: Path) -> None:
    root = tmp_path / "tpl"
    root.mkdir()
    (root / "src").mkdir()
    _ = (root / "src" / "hi.txt").write_text("x", encoding="utf-8")
    dest = tmp_path / "dest"
    dest.mkdir()
    _ = (dest / "old.txt").write_text("old", encoding="utf-8")
    with pytest.raises(DestinationNotEmptyException):
        _ = service.generate(root, {}, dest)


def _gated_spec(selected: list[str]) -> list[TemplateVariable]:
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


def test_resolve_values_when_excluded_skips_maven(service: GenerationService) -> None:
    values = service.resolve_values(_gated_spec([]), {"required_services": []})
    assert values == {"required_services": []}


def test_resolve_values_preset_on_when_excluded_raises(service: GenerationService) -> None:
    with pytest.raises(WhenExcludedVariablePresetException):
        _ = service.resolve_values(_gated_spec([]), {"v": "1.0.0", "required_services": []})


def test_resolve_values_when_included_keeps_pinned_value(service: GenerationService) -> None:
    values = service.resolve_values(_gated_spec(["a"]), {"v": "9.9.9", "required_services": ["a"]})
    assert values["v"] == "9.9.9"
