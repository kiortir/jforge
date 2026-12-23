import time

import typer
from rich.progress import track

app = typer.Typer()


@app.command("init")
def init():
    """
    Создать новый проект
    """
    project_name = typer.prompt("Как будет называться новый проект?")
    typer.echo(project_name)
    total = 0
    for value in track(range(100), description="Processing..."):
        # Fake processing time
        time.sleep(0.01)
        total += 1
    print(f"Processed {total} things.")
