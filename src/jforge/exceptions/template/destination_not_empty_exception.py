from pathlib import Path

from jforge.exceptions.base import JForgeException


class DestinationNotEmptyException(JForgeException):
    def __init__(self, dest: Path) -> None:
        self.dest: Path = Path(dest)
        super().__init__(f"Целевая папка '{self.dest}' не пуста")
