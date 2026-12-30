"""Per-directory ``jforge.yml`` configs gating template folders and files.

A ``jforge.yml`` placed in any folder under ``src/`` scopes directives to
that folder and its subtree. Two directives exist:

``when``
    A bare jinja2 expression (same language as variable ``when`` gates).
    A falsy result prunes the whole folder subtree from generation; configs
    deeper inside the pruned subtree are never read.
``files``
    A mapping of file names to per-file ``when`` expressions. A falsy
    result excludes that single file.

The config file itself is template metadata and never reaches the
generated project. Parsing is strict: unknown keys, wrong types, empty
directives and ``files`` entries pointing at missing files are errors,
in the spirit of StrictUndefined.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import yaml
from jinja2 import StrictUndefined
from jinja2.sandbox import ImmutableSandboxedEnvironment

from jforge.exceptions.template import InvalidTemplateConfigException
from jforge.template.render_errors import RENDER_ERRORS, exc_message
from jforge.template.types import TemplateValues

__all__ = ["CONFIG_NAME", "DirGate", "FileGate", "evaluate_when", "load_dir_config"]

CONFIG_NAME = "jforge.yml"

_ALLOWED_KEYS = ("when", "files")
_ALLOWED_FILE_KEYS = ("when",)

# Parity with variable ``when`` gating: a bare expression in a sandboxed
# environment, no filters. Undefined names fail via StrictUndefined.
_ENV = ImmutableSandboxedEnvironment(undefined=StrictUndefined)


@dataclass(frozen=True)
class FileGate:
    when: str


@dataclass(frozen=True)
class DirGate:
    when: str | None
    files: Mapping[str, FileGate]


def load_dir_config(directory: Path) -> DirGate | None:
    """Load and strictly validate ``jforge.yml`` of ``directory``.

    :returns: ``None`` when the directory carries no ``jforge.yml``.
    :raises InvalidTemplateConfigException: on YAML errors, unknown keys,
        wrong types or empty directives.
    """
    config_path = directory / CONFIG_NAME
    if not config_path.is_file():
        return None

    try:
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except (yaml.YAMLError, UnicodeDecodeError) as exc:
        raise InvalidTemplateConfigException(
            f"{config_path}: не удалось разобрать файл: {exc}"
        ) from exc

    if not isinstance(raw, Mapping):
        raise InvalidTemplateConfigException(
            f"{config_path}: ожидается отображение ключ: значение, "
            f"получено {type(raw).__name__}"
        )
    _require_string_keys(config_path, raw)

    unknown = sorted(set(raw) - set(_ALLOWED_KEYS))
    if unknown:
        raise InvalidTemplateConfigException(
            f"{config_path}: неизвестные ключи: {', '.join(unknown)}; "
            f"допустимы: {', '.join(_ALLOWED_KEYS)}"
        )

    when = raw.get("when")
    if when is not None and not isinstance(when, str):
        raise InvalidTemplateConfigException(
            f"{config_path}: 'when' должен быть строкой-выражением"
        )

    files: dict[str, FileGate] = {}
    files_raw = raw.get("files")
    if files_raw is not None:
        if not isinstance(files_raw, Mapping):
            raise InvalidTemplateConfigException(
                f"{config_path}: 'files' должен быть отображением имён файлов"
            )
        if not files_raw:
            raise InvalidTemplateConfigException(
                f"{config_path}: 'files' не может быть пустым"
            )
        _require_string_keys(config_path, files_raw, section="files")
        for name, entry in files_raw.items():
            files[name] = _parse_file_gate(config_path, name, entry)

    if when is None and not files:
        raise InvalidTemplateConfigException(
            f"{config_path}: нет ни одной директивы (when, files)"
        )

    return DirGate(when=when, files=files)


def _parse_file_gate(config_path: Path, name: str, entry: object) -> FileGate:
    if not isinstance(entry, Mapping):
        raise InvalidTemplateConfigException(
            f"{config_path}: files['{name}'] должен быть отображением с ключом 'when'"
        )
    _require_string_keys(config_path, entry, section=f"files['{name}']")
    unknown = sorted(set(entry) - set(_ALLOWED_FILE_KEYS))
    if unknown:
        raise InvalidTemplateConfigException(
            f"{config_path}: files['{name}']: неизвестные ключи: "
            f"{', '.join(unknown)}; допустимы: {', '.join(_ALLOWED_FILE_KEYS)}"
        )
    file_when = entry.get("when")
    if not isinstance(file_when, str) or not file_when.strip():
        raise InvalidTemplateConfigException(
            f"{config_path}: files['{name}'] без директивы when не имеет смысла"
        )
    return FileGate(when=file_when)


def _require_string_keys(
    config_path: Path, mapping: Mapping[object, object], section: str = ""
) -> None:
    prefix = f"{section}: " if section else ""
    for key in mapping:
        if not isinstance(key, str):
            raise InvalidTemplateConfigException(
                f"{config_path}: {prefix}ключи должны быть строками, "
                f"получен {type(key).__name__}"
            )


def evaluate_when(expression: str, config_path: Path, values: TemplateValues) -> bool:
    """Evaluate a ``jforge.yml`` ``when`` expression against resolved values.

    :raises InvalidTemplateConfigException: if the expression fails to
        evaluate (syntax error, unknown name, sandbox violation).
    """
    try:
        return bool(_ENV.compile_expression(expression)(**values))
    except RENDER_ERRORS as exc:
        raise InvalidTemplateConfigException(
            f"Ошибка вычисления when из {config_path} ({expression}): {exc_message(exc)}"
        ) from exc
