import typer

from jforge.cli.prompts.repository.entrypoint import select_repo

app = typer.Typer()


@app.command("add")
def add():
    """
    Добавить репозиторий шаблона
    """
    repo_type = select_repo()
    typer.echo(repo_type)
