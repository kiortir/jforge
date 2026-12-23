from pathlib import Path


class DestinationNotEmptyException(Exception):

    def __init__(self, dest: Path) -> None:
        self.dest = Path(dest)
        super().__init__(f"Целевая папка '{self.dest}' не пуста")
