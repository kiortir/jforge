import typer

from jforge.cli.commands import repo, trust
from jforge.cli.commands.create import create

app = typer.Typer(name="jforge", help="Java microservice generator")

app.add_typer(repo.app, name="repo", help="Управлять репозиториями шаблонов")
app.add_typer(trust.app, name="trust", help="Управлять доверием к шаблонам с кодом")
app.command()(create)


def main() -> None:
    app()


if __name__ == "__main__":
    app()
