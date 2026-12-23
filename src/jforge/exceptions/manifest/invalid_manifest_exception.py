from pathlib import Path


class InvalidManifestException(Exception):

    def __init__(self, manifest_path: Path) -> None:
        super().__init__(f"Некорректный файл манифеста: {manifest_path}")
