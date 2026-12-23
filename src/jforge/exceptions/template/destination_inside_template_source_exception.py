from pathlib import Path


class DestinationInsideTemplateSourceException(Exception):

    def __init__(self, dest: Path, source: Path) -> None:
        self.dest = Path(dest)
        self.source = Path(source)
        super().__init__(
            f"Целевая папка '{self.dest}' не может совпадать с исходной папкой "
            f"шаблона '{self.source}' или находиться внутри неё"
        )
