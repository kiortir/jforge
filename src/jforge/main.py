import typer

from jforge.cli.commands import cache, trust
from jforge.cli.commands.create import create

app = typer.Typer(name="jforge", help="Генератор проектов из готовых шаблонов")

app.add_typer(trust.app, name="trust", help="Управлять доверием к шаблонам с кодом")
app.add_typer(cache.app, name="cache", help="Управлять кэшем шаблонов")
_ = app.command()(create)


def main() -> None:
    app()


if __name__ == "__main__":
    app()
