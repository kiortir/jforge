from pathlib import Path

from jforge.exceptions.base import JForgeException


class TemplateSourceNotFoundException(JForgeException):
    def __init__(self, path: Path) -> None:
        self.path: Path = Path(path)
        super().__init__(f"Исходная папка шаблона не найдена: {self.path}")
