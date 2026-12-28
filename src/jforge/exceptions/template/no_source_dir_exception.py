from pathlib import Path

from jforge.exceptions.base import JForgeException


class NoSourceDirException(JForgeException):
    def __init__(self, template: Path) -> None:
        self.template: Path = Path(template)
        super().__init__(f"В шаблоне '{self.template}' нет папки src с контентом шаблона")
