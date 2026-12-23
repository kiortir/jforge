class NoManifestException(Exception):

    def __init__(
        self,
        message: str = "Не найден файл манифеста шаблона (manifest.yml/.yaml/.json)",
    ) -> None:
        super().__init__(message)
