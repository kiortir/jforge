import re
from pathlib import Path

from jforge.dto.config.repository import GitRepositoryMeta
from jforge.dto.template.manifest import TemplateVariable
from jforge.exceptions.template import InvalidTemplateSourceException
from jforge.service.cache import git_cache_id, split_url_branch
from jforge.template.computed import resolve_computed
from jforge.template.renderer import render_template
from jforge.template.resolvers.factory import resolve_typed
from jforge.template.template import ProjectTemplate
from jforge.template.types import TemplateValues
from jforge.template.when import filter_when

_URL_SCHEMES = ("https://", "http://", "ssh://", "git://", "git@")
_SCP_LIKE_URL = re.compile(r"^[A-Za-z0-9._~-]+@[A-Za-z0-9._~-]+:[^/].*$")


def _looks_like_git_url(arg: str) -> bool:
    return arg.startswith(_URL_SCHEMES) or bool(_SCP_LIKE_URL.match(arg))


class GenerationService:
    def resolve_template_meta(self, arg: str) -> GitRepositoryMeta:
        try:
            url, branch = split_url_branch(arg)
        except ValueError:
            raise InvalidTemplateSourceException(arg) from None
        if not _looks_like_git_url(url):
            raise InvalidTemplateSourceException(arg)
        return GitRepositoryMeta(id=git_cache_id(url, branch), url=url, branch=branch)

    def get_variable_specs(self, template: ProjectTemplate) -> list[TemplateVariable]:
        return list(template.manifest.variables)

    def resolve_values(
        self, specs: list[TemplateVariable], values: TemplateValues
    ) -> TemplateValues:
        """Resolve computed variables first, then typed (resolver-backed) variables.

        Computed results merge into ``values`` before typed resolution, and
        preset keys (pins) are kept as-is by both resolvers. Between the two,
        ``when`` conditions gate which typed variables resolve at all: a falsy
        condition drops the spec, so no request is made for it.
        """
        values.update(resolve_computed(specs, values))
        active_specs = filter_when(specs, values)
        return resolve_typed(active_specs, values)

    def generate(self, template_path: Path, values: TemplateValues, dest: Path) -> Path:
        return render_template(template_path, dest, values)
