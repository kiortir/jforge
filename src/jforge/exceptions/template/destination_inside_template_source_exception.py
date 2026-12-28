from pathlib import Path

from jforge.exceptions.base import JForgeException


class DestinationInsideTemplateSourceException(JForgeException):
    def __init__(self, dest: Path, source: Path) -> None:
        self.dest: Path = Path(dest)
        self.source: Path = Path(source)
        super().__init__(
            f"Целевая папка '{self.dest}' не может совпадать с исходной папкой "
            + f"шаблона '{self.source}' или находиться внутри неё"
        )
