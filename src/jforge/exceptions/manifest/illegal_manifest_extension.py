from jforge.exceptions.base import JForgeException


class IllegalManifestExtension(JForgeException):
    def __init__(self) -> None:
        super().__init__("Манифест должен быть файлом .yml/.yaml/.json")
