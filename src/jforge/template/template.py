from pathlib import Path
from threading import Lock

from pydantic import ValidationError

from jforge.dto.template.manifest import TemplateManifest

from jforge.exceptions.manifest import (
    NoManifestException,
    IllegalManifestExtension,
    InvalidManifestException,
    MultipleManifestException,
)

from .utils.manifest_loader import ManifestLoader
from .utils.manifest_loader.exceptions import NoParserFound, ParsingException

# The only manifest file names the template format recognizes. Renderer
# and the plugin runner share this constant so the convention cannot
# drift between them.
MANIFEST_NAMES: tuple[str, ...] = ("manifest.yml", "manifest.yaml", "manifest.json")


def _format_validation_error(error: ValidationError) -> str:
    first = error.errors()[0]
    location = ".".join(str(part) for part in first["loc"])
    message = first["msg"]
    if location:
        return f"{location}: {message}"
    return message


class ProjectTemplate:

    def __init__(self, path: Path):
        self.path = path
        self._manifest: TemplateManifest | None = None
        self._manifest_lock = Lock()

    @property
    def manifest(self) -> TemplateManifest:
        with self._manifest_lock:
            if self._manifest is None:
                self._manifest = self._load_manifest()
            return self._manifest

    def _load_manifest(self) -> TemplateManifest:
        manifest_path = self._find_manifest()
        try:
            parser = ManifestLoader(manifest_path)
        except NoParserFound as exc:
            raise IllegalManifestExtension() from exc

        try:
            manifest_data = parser.parse()
            manifest = TemplateManifest.model_validate(manifest_data)
        except ParsingException as exc:
            raise InvalidManifestException(manifest_path) from exc
        except ValidationError as exc:
            raise InvalidManifestException(
                manifest_path, _format_validation_error(exc)
            ) from exc
        return manifest

    def _find_manifest(self) -> Path:
        manifest_files = [
            path
            for name in MANIFEST_NAMES
            if (path := self.path / name).exists()
        ]

        if not manifest_files:
            raise NoManifestException()

        if len(manifest_files) > 1:
            manifest_filenames = ", ".join(file.name for file in manifest_files)
            raise MultipleManifestException(
                f"Шаблон {self.path.name} содержит несколько файлов манифеста: {manifest_filenames}"
            )

        chosen_manifest = manifest_files[0]

        return chosen_manifest
