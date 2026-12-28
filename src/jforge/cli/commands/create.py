import sys
from pathlib import Path
from typing import Annotated

import questionary
import typer

from jforge.cli.dependencies import build_dependencies
from jforge.cli.prompts.variables import ask_variables
from jforge.exceptions import JForgeException
from jforge.exceptions.plugins import PluginExecutionException
from jforge.repository.template.factory import open_repository
from jforge.template.types import TemplateValues


def _parse_set_values(raw_values: list[str] | None) -> TemplateValues:
    preset: TemplateValues = {}
    for raw in raw_values or []:
        key, separator, value = raw.partition("=")
        if not separator or not key:
            typer.echo(f"Неверный формат --set, ожидается KEY=VALUE: '{raw}'")
            raise typer.Exit(1)
        preset[key] = value
    return preset


def _resolve_dest(dest: Path | None) -> Path:
    if dest is not None:
        return dest
    answer = questionary.path("Путь для создания проекта").ask()
    if answer is None:
        raise KeyboardInterrupt()
    return Path(answer)


def create(
    template: Annotated[str, typer.Argument(help="Путь к шаблону или git URL")],
    dest: Annotated[Path | None, typer.Argument(help="Папка нового проекта")] = None,
    set_values: Annotated[list[str] | None, typer.Option("--set", help="KEY=VALUE")] = None,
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
    deps = build_dependencies()
    service = deps.generation_service
    runner = deps.plugin_runner
    try:
        meta = service.resolve_template_meta(template)
        with open_repository(meta, deps.config_manager.data_dir) as tpl:
            specs = service.get_variable_specs(tpl)
            values = ask_variables(specs, preset)
            values = service.resolve_values(specs, values)
            values = runner.run_pre_render(
                specs,
                meta.identity_string,
                tpl.manifest.meta.name,
                tpl.path,
                values,
                trust_flag=trust,
                interactive=sys.stdin.isatty(),
            )
            dest_path = _resolve_dest(dest)
            service.ensure_dest_not_in_source(meta, dest_path)
            result = service.generate(tpl.path, values, dest_path)
            # The post-hook seam stays inside the with block: repositories
            # yield a temporary template copy that is removed on exit. The
            # project is already generated, so a post-hook failure reports
            # both facts and keeps the project on disk.
            try:
                runner.run_post_render(
                    specs,
                    meta.identity_string,
                    tpl.manifest.meta.name,
                    tpl.path,
                    values,
                    trust_flag=trust,
                    interactive=sys.stdin.isatty(),
                    dest=dest_path,
                )
            except PluginExecutionException as exc:
                typer.echo(f"Проект создан, но пост-хук упал: {exc}")
                raise typer.Exit(1)
    except JForgeException as exc:
        typer.echo(str(exc))
        raise typer.Exit(1)
    except KeyboardInterrupt:
        typer.echo("Отменено")
        raise typer.Exit(1)
    typer.echo(f"Проект создан: {result}")
