import typer

from jforge.cli.commands import repo
from jforge.cli.commands.create import create

app = typer.Typer(name="jforge", help="Java microservice generator")

app.add_typer(repo.app, name="repo", help="Управлять репозиториями шаблонов")
app.command()(create)


def main() -> None:
    app()

if __name__ == "__main__":
    app()
