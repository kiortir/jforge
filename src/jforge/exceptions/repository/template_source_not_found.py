from pathlib import Path


class TemplateSourceNotFoundException(RuntimeError):

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        super().__init__(f"Исходная папка шаблона не найдена: {self.path}")
