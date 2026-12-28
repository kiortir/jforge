from pathlib import Path

from jforge.exceptions.base import JForgeException


class InvalidManifestException(JForgeException):
    def __init__(self, manifest_path: Path, detail: str | None = None) -> None:
        self.manifest_path: Path = Path(manifest_path)
        self.detail: str | None = detail
        message = f"Некорректный файл манифеста: {self.manifest_path}"
        if detail:
            message = f"{message} — {detail}"
        super().__init__(message)
