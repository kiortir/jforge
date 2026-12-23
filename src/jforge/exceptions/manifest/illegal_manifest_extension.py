class IllegalManifestExtension(Exception):

    def __init__(
        self,
        message: str = "Манифест должен быть файлом .yml/.yaml/.json",
    ) -> None:
        super().__init__(message)
