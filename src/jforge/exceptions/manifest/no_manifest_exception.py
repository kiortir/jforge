from jforge.exceptions.base import JForgeException


class NoManifestException(JForgeException):
    def __init__(self) -> None:
        super().__init__("Не найден файл манифеста шаблона (manifest.yml/.yaml/.json)")
