import re
from pathlib import Path

from jforge.dto.config.repository import (
    GitRepositoryMeta,
    LocalRepositoryMeta,
    RepositoryMeta,
)
from jforge.dto.template.manifest import TemplateVariable
from jforge.exceptions.template import InvalidTemplateSourceException
from jforge.service.repository_manager import RepositoryManager
from jforge.template.renderer import render_template
from jforge.template.template import ProjectTemplate

_URL_SCHEMES = ("https://", "http://", "ssh://", "git://", "git@")
_SCP_LIKE_URL = re.compile(r"^[A-Za-z0-9._~-]+@[A-Za-z0-9._~-]+:[^/].*$")


def _looks_like_git_url(arg: str) -> bool:
    return arg.startswith(_URL_SCHEMES) or bool(_SCP_LIKE_URL.match(arg))


class GenerationService:

    def __init__(self, repository_manager: RepositoryManager):
        self.repository_manager = repository_manager

    def get_registered(self) -> tuple[RepositoryMeta, ...]:
        return self.repository_manager.get_list()

    def resolve_template_meta(self, arg: str) -> RepositoryMeta:
        if Path(arg).is_dir():
            return LocalRepositoryMeta(path=Path(arg))
        if _looks_like_git_url(arg):
            return GitRepositoryMeta(url=arg)
        raise InvalidTemplateSourceException(arg)

    def get_variable_specs(self, template: ProjectTemplate) -> list[TemplateVariable]:
        return list(template.manifest.variables)

    def generate(self, template_path: Path, values: dict[str, str], dest: Path) -> Path:
        return render_template(template_path, dest, values)
