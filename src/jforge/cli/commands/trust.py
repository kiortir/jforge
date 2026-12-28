from typing import Annotated

import typer

from jforge.cli.dependencies import build_app_dirs
from jforge.config import TrustManager

app = typer.Typer()


def _build_manager() -> TrustManager:
    return TrustManager(build_app_dirs().data_dir)


@app.command("list")
def list_trusted():
    """
    Показать шаблоны, которым доверяет пользователь
    """
    entries = _build_manager().list_entries()
    if not entries:
        typer.echo("Доверенных шаблонов нет")
        return
    for entry in entries:
        typer.echo(f"{entry.identity} — {entry.plugin_hash[:8]} (с {entry.created_at:%Y-%m-%d})")


@app.command()
def revoke(
    identity: Annotated[str, typer.Argument(help="Идентификатор шаблона")],
):
    """
    Отозвать доверие у шаблона
    """
    removed = _build_manager().revoke(identity)
    if removed:
        typer.echo(f"Доверие отозвано: {identity} (записей: {removed})")
        return
    typer.echo(f"Доверие не найдено: {identity}")
    raise typer.Exit(1)
