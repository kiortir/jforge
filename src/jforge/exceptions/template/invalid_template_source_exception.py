class InvalidTemplateSourceException(Exception):

    def __init__(self, arg: str) -> None:
        self.arg = arg
        super().__init__(f"'{self.arg}' не является существующей папкой или git URL")
