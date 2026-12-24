from pathlib import Path


class NoSourceDirException(Exception):

    def __init__(self, template: Path) -> None:
        self.template = Path(template)
        super().__init__(
            f"В шаблоне '{self.template}' нет папки src с контентом шаблона"
        )
