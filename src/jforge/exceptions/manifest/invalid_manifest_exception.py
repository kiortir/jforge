from pathlib import Path


class InvalidManifestException(Exception):

    def __init__(self, manifest_path: Path, detail: str | None = None) -> None:
        self.manifest_path = Path(manifest_path)
        self.detail = detail
        message = f"Некорректный файл манифеста: {self.manifest_path}"
        if detail:
            message = f"{message} — {detail}"
        super().__init__(message)
