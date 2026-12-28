from jforge.exceptions.base import JForgeException


class InvalidTemplateSourceException(JForgeException):
    def __init__(self, arg: str) -> None:
        self.arg: str = arg
        super().__init__(f"'{self.arg}' не является существующей папкой или git URL")
