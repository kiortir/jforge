import re
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

from jforge.dto.config.repository import (
    GitRepositoryMeta,
    LocalRepositoryMeta,
    RepositoryMeta,
)
from jforge.dto.template.manifest import TemplateVariable
from jforge.exceptions.template import (
    DestinationInsideTemplateSourceException,
    InvalidTemplateSourceException,
)
from jforge.service.repository_manager import RepositoryManager
from jforge.template.computed import resolve_computed
from jforge.template.maven import resolve_maven
from jforge.template.renderer import render_template
from jforge.template.template import ProjectTemplate
from jforge.template.types import TemplateValues
from jforge.template.when import filter_when

_URL_SCHEMES = ("https://", "http://", "ssh://", "git://", "git@")
_SCP_LIKE_URL = re.compile(r"^[A-Za-z0-9._~-]+@[A-Za-z0-9._~-]+:[^/].*$")


def _looks_like_git_url(arg: str) -> bool:
    return arg.startswith(_URL_SCHEMES) or bool(_SCP_LIKE_URL.match(arg))


def _direct_source_id(identity: str) -> UUID:
    return uuid5(NAMESPACE_URL, identity)


def _git_source_identity(url: str, branch: str | None) -> str:
    return url if branch is None else f"{url}#{branch}"


class GenerationService:

    def __init__(self, repository_manager: RepositoryManager):
        self.repository_manager = repository_manager

    def get_registered(self) -> tuple[RepositoryMeta, ...]:
        return self.repository_manager.get_list()

    def resolve_template_meta(self, arg: str) -> RepositoryMeta:
        if Path(arg).is_dir():
            identity = str(Path(arg).resolve())
            return LocalRepositoryMeta(id=_direct_source_id(identity), path=Path(arg))
        if _looks_like_git_url(arg):
            identity = _git_source_identity(arg, branch=None)
            return GitRepositoryMeta(id=_direct_source_id(identity), url=arg)
        raise InvalidTemplateSourceException(arg)

    def get_variable_specs(self, template: ProjectTemplate) -> list[TemplateVariable]:
        return list(template.manifest.variables)

    def resolve_values(
        self, specs: list[TemplateVariable], values: TemplateValues
    ) -> TemplateValues:
        """Resolve computed variables first, then typed (maven) variables.

        Computed results merge into ``values`` before maven resolution, and
        preset keys (pins) are kept as-is by both resolvers. Between the two,
        ``when`` conditions gate which typed variables resolve at all: a falsy
        condition drops the spec, so no request is made for it.
        """
        values.update(resolve_computed(specs, values))
        active_specs = filter_when(specs, values)
        return resolve_maven(active_specs, values)

    def ensure_dest_not_in_source(self, meta: RepositoryMeta, dest: Path) -> None:
        if not isinstance(meta, LocalRepositoryMeta):
            return
        source = meta.path.resolve()
        dest_resolved = Path(dest).resolve()
        if dest_resolved == source or source in dest_resolved.parents:
            raise DestinationInsideTemplateSourceException(dest, meta.path)

    def generate(self, template_path: Path, values: TemplateValues, dest: Path) -> Path:
        return render_template(template_path, dest, values)
