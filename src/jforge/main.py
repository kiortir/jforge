import typer
from jforge.cli.commands import repo
from jforge.cli.commands import init

app = typer.Typer(name="jforge", help="Java microservice generator")

app.add_typer(repo.app, name="repo", help="Управлять репозиториями шаблонов")
app.add_typer(init.app)


def main() -> None:
    app()


if __name__ == "__main__":
    app()
