from pathlib import Path
from typing import Annotated

import questionary
import typer

from jforge.cli.prompts.repository.entrypoint import select_registered_repository
from jforge.cli.prompts.variables import ask_variables
from jforge.config.local_config import LocalConfigManager
from jforge.dto.config.repository import RepositoryMeta
from jforge.exceptions.manifest import (
    IllegalManifestExtension,
    InvalidManifestException,
    MultipleManifestException,
    NoManifestException,
)
from jforge.exceptions.prompt import (
    MissingVariableValueException,
    UnknownVariableException,
)
from jforge.exceptions.repository import (
    RepositoryBranchCheckoutException,
    RepositoryCloneException,
    TemplateSourceNotFoundException,
)
from jforge.exceptions.template import (
    DestinationInsideTemplateSourceException,
    DestinationNotEmptyException,
    InvalidTemplateSourceException,
    TemplateRenderException,
)
from jforge.repository.template.factory import open_repository
from jforge.service.generation import GenerationService
from jforge.service.repository_manager import RepositoryManager

_DOMAIN_EXCEPTIONS = (
    NoManifestException,
    MultipleManifestException,
    InvalidManifestException,
    IllegalManifestExtension,
    InvalidTemplateSourceException,
    DestinationInsideTemplateSourceException,
    DestinationNotEmptyException,
    TemplateRenderException,
    TemplateSourceNotFoundException,
    RepositoryCloneException,
    RepositoryBranchCheckoutException,
    UnknownVariableException,
    MissingVariableValueException,
)

_NO_REGISTERED_MESSAGE = (
    "Нет зарегистрированных репозиториев шаблонов. "
    "Добавьте их командой: jforge repo add"
)


def _parse_set_values(raw_values: list[str] | None) -> dict[str, str]:
    preset: dict[str, str] = {}
    for raw in raw_values or []:
        key, separator, value = raw.partition("=")
        if not separator or not key:
            typer.echo(f"Неверный формат --set, ожидается KEY=VALUE: '{raw}'")
            raise typer.Exit(1)
        preset[key] = value
    return preset


def _resolve_meta(
    service: GenerationService,
    template: str | None,
) -> RepositoryMeta:
    """Resolve the template source: explicit argument or registered selection."""
    if template is not None:
        return service.resolve_template_meta(template)
    registered = service.get_registered()
    if not registered:
        typer.echo(_NO_REGISTERED_MESSAGE)
        raise typer.Exit(1)
    return select_registered_repository(registered)


def _resolve_dest(dest: Path | None) -> Path:
    if dest is not None:
        return dest
    answer = questionary.path("Путь для создания проекта").ask()
    if answer is None:
        raise KeyboardInterrupt()
    return Path(answer)


def create(
    template: Annotated[
        str | None, typer.Argument(help="Путь к шаблону или git URL")
    ] = None,
    dest: Annotated[
        Path | None, typer.Argument(help="Папка нового проекта")
    ] = None,
    set_values: Annotated[
        list[str] | None, typer.Option("--set", help="KEY=VALUE")
    ] = None,
    # Declared in Task 10; consumed by the plugin runner wiring (Task 13).
    trust: Annotated[
        bool | None,
        typer.Option(
            "--trust/--no-trust",
            help="Одноразовое согласие на исполняемый код шаблона",
        ),
    ] = None,
) -> None:
    """
    Создать проект из шаблона
    """
    preset = _parse_set_values(set_values)
    config_manager = LocalConfigManager()
    service = GenerationService(RepositoryManager(config_manager))
    try:
        meta = _resolve_meta(service, template)
        with open_repository(meta, config_manager.data_dir) as tpl:
            specs = service.get_variable_specs(tpl)
            values = ask_variables(specs, preset)
            dest_path = _resolve_dest(dest)
            service.ensure_dest_not_in_source(meta, dest_path)
            result = service.generate(tpl.path, values, dest_path)
    except _DOMAIN_EXCEPTIONS as exc:
        typer.echo(str(exc))
        raise typer.Exit(1)
    except KeyboardInterrupt:
        typer.echo("Отменено")
        raise typer.Exit(1)
    typer.echo(f"Проект создан: {result}")
