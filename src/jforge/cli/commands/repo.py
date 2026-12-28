import typer

from jforge.cli.dependencies import build_config_manager
from jforge.cli.prompts.repository.entrypoint import select_repo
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
        RepositoryManager(build_config_manager()).add(meta)
    except RepositoryAlreadyExistsException:
        typer.echo("Такой репозиторий уже добавлен")
        raise typer.Exit(1)
    typer.echo("Репозиторий добавлен")
