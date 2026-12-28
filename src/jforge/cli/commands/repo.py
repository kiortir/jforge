import typer

from jforge.cli.prompts.repository.entrypoint import select_repo
from jforge.config.local_config import LocalConfigManager
from jforge.exceptions.repository import RepositoryAlreadyExistsException
from jforge.service.repository_manager import RepositoryManager

app = typer.Typer()


@app.command("add")
def add():
    """
    Добавить репозиторий шаблона
    """
    meta = select_repo()
    try:
        RepositoryManager(LocalConfigManager()).add(meta)
    except RepositoryAlreadyExistsException:
        typer.echo("Такой репозиторий уже добавлен")
        raise typer.Exit(1)
    typer.echo("Репозиторий добавлен")
