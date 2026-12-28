from typing import Annotated

import typer

from jforge.cli.dependencies import build_app_dirs
from jforge.service.cache import CacheManager

app = typer.Typer()


def _build_manager() -> CacheManager:
    return CacheManager(build_app_dirs().data_dir)


def _format_size(nbytes: int) -> str:
    """Render a byte count as B, KB or MB (one decimal for KB/MB)."""
    if nbytes < 1024:
        return f"{nbytes} B"
    if nbytes < 1024**2:
        return f"{nbytes / 1024:.1f} KB"
    return f"{nbytes / 1024**2:.1f} MB"


@app.command("list")
def list_entries():
    """
    Показать кэш шаблонов
    """
    entries = _build_manager().list_entries()
    if not entries:
        typer.echo("Кэш пуст")
        return
    for entry in entries:
        branch = f"#{entry.branch}" if entry.branch else ""
        typer.echo(f"{entry.id}  {entry.url or '-'}{branch}  {_format_size(entry.size_bytes)}")


@app.command()
def clean(
    key: Annotated[str | None, typer.Argument(help="ID кэша, git URL или url#branch")] = None,
):
    """
    Очистить кэш шаблонов
    """
    manager = _build_manager()
    if key is None:
        removed = manager.clean_all()
        typer.echo(f"Кэш очищен (удалено записей: {removed})")
        return
    removed = manager.clean_one(key)
    if not removed:
        typer.echo(f"Записи не найдены: {key}")
        raise typer.Exit(1)
    typer.echo(f"Удалено записей: {removed}")
