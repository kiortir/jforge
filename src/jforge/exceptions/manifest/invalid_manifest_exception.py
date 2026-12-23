from pathlib import Path


class InvalidManifestException(Exception):

    def __init__(self, manifest_path: Path) -> None:
        self.manifest_path = Path(manifest_path)
        super().__init__(f"Некорректный файл манифеста: {self.manifest_path}")
