class NoManifestException(Exception):

    def __init__(self) -> None:
        super().__init__("Не найден файл манифеста шаблона (manifest.yml/.yaml/.json)")
