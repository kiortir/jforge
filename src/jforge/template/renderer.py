import os
import re
import shutil
import tempfile
from pathlib import Path

from jinja2 import StrictUndefined
from jinja2.sandbox import ImmutableSandboxedEnvironment

from jforge.exceptions.template import (
    DestinationNotEmptyException,
    InvalidTemplateConfigException,
    NoSourceDirException,
    TemplateRenderException,
)
from jforge.template.config import CONFIG_NAME, evaluate_when, load_dir_config
from jforge.template.filters import SAFE_FILTERS
from jforge.template.render_errors import RENDER_ERRORS, exc_message
from jforge.template.types import TemplateValues

_ENV = ImmutableSandboxedEnvironment(
    undefined=StrictUndefined,
    keep_trailing_newline=True,
    trim_blocks=True,
    lstrip_blocks=True,
)
_ENV.filters.update(SAFE_FILTERS)


def render_template(template_path: Path, dest: Path, values: TemplateValues) -> Path:
    template_path = Path(template_path)
    dest = Path(dest)

    template_root = template_path.resolve()
    # Convention: the manifest sits at the template root, the rendered content
    # lives in src/. A template without src/ is invalid - fail before any
    # destination checks so a broken template never touches the filesystem.
    source_root = template_path / "src"
    if not source_root.is_dir():
        raise NoSourceDirException(template_path)

    # Per-directory jforge.yml gates are collected up front: an invalid
    # config or a failing when expression aborts the run before the
    # destination is touched at all.
    skip_dirs, skip_files = _collect_exclusions(source_root, values)

    dest_resolved = dest.resolve()
    if dest_resolved.is_relative_to(template_root):
        raise TemplateRenderException(
            f"Целевая папка '{dest}' находится внутри папки шаблона '{template_path}'"
        )

    if dest.is_dir() and any(dest.iterdir()):
        raise DestinationNotEmptyException(dest)

    if dest.exists() and not dest.is_dir():
        raise TemplateRenderException(f"Не удалось создать папку {dest}: путь уже занят файлом")

    staging, created_ancestors = _create_staging_dir(dest)
    try:
        _render_tree(source_root, staging, dest, values, skip_dirs, skip_files)
        _move_into_place(staging, dest)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        _remove_created_ancestors(created_ancestors)
        raise

    return dest


def _render_tree(
    source_root: Path,
    staging: Path,
    dest: Path,
    values: TemplateValues,
    skip_dirs: frozenset[Path],
    skip_files: frozenset[Path],
) -> None:
    for source in source_root.rglob("*"):
        if source.name == CONFIG_NAME:
            continue
        if source in skip_files or _is_pruned(source, skip_dirs):
            continue
        rel = source.relative_to(source_root)
        rendered_parts: list[str] = []
        for segment in rel.parts:
            rendered_parts.extend(_render_segment(segment, rel, values))
        rendered_rel = Path(*rendered_parts)
        if source.is_dir():
            # Directories materialize lazily: _render_file creates the
            # parent chain for every written file, so folders whose
            # content is fully gated out never appear in the output.
            continue
        _render_file(source, staging / rendered_rel, dest / rendered_rel, rel, values)


def _create_staging_dir(dest: Path) -> tuple[Path, tuple[Path, ...]]:
    created: list[Path] = []
    try:
        missing: list[Path] = []
        parent = dest.parent
        while not parent.exists():
            missing.append(parent)
            if parent == parent.parent:
                break
            parent = parent.parent
        for directory in reversed(missing):
            directory.mkdir()
            created.append(directory)
        staging = Path(tempfile.mkdtemp(prefix=".jforge-staging-", dir=dest.parent))
        return staging, tuple(created)
    except OSError as exc:
        _remove_created_ancestors(created)
        raise TemplateRenderException(f"Не удалось создать папку {dest}: {exc}") from exc


def _remove_created_ancestors(created: tuple[Path, ...] | list[Path]) -> None:
    for directory in reversed(created):
        try:
            directory.rmdir()
        except OSError:
            pass


def _move_into_place(staging: Path, dest: Path) -> None:
    try:
        if dest.is_dir():
            dest.rmdir()
        staging.rename(dest)
    except OSError as exc:
        raise TemplateRenderException(f"Не удалось переместить проект в {dest}: {exc}") from exc


def _render_segment(segment: str, rel: Path, values: TemplateValues) -> list[str]:
    try:
        rendered = _ENV.from_string(segment).render(**values)
    except RENDER_ERRORS as exc:
        raise TemplateRenderException(f"Ошибка рендеринга {rel}: {exc_message(exc)}") from exc
    if not rendered or ".." in rendered or ":" in rendered:
        raise TemplateRenderException(
            f"Небезопасное имя '{rendered}' из сегмента '{segment}' ({rel})"
        )
    parts = re.split(r"[/\\]", rendered)
    if any(not part or part in (".", "..") for part in parts):
        raise TemplateRenderException(
            f"Небезопасное имя '{rendered}' из сегмента '{segment}' ({rel})"
        )
    return parts


def _render_file(
    source: Path, target: Path, display: Path, rel: Path, values: TemplateValues
) -> None:
    content = source.read_bytes()
    try:
        rendered = _ENV.from_string(content.decode("utf-8")).render(**values)
        payload = rendered.encode("utf-8")
    except UnicodeDecodeError:
        payload = content
    except RENDER_ERRORS as exc:
        raise TemplateRenderException(f"Ошибка рендеринга {rel}: {exc_message(exc)}") from exc

    try:
        _mkdir(target.parent, display.parent)
        target.write_bytes(payload)
    except OSError as exc:
        raise TemplateRenderException(f"Не удалось записать файл {display}: {exc}") from exc


def _mkdir(target: Path, display: Path) -> None:
    try:
        target.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise TemplateRenderException(f"Не удалось создать папку {display}: {exc}") from exc


def _collect_exclusions(
    source_root: Path, values: TemplateValues
) -> tuple[frozenset[Path], frozenset[Path]]:
    """Evaluate every reachable ``jforge.yml``, top-down.

    A falsy folder ``when`` prunes the subtree: deeper configs are never
    read, so a broken config inside a pruned folder cannot fail the run.
    """
    skip_dirs: list[Path] = []
    skip_files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(source_root):
        current = Path(dirpath)
        gate = load_dir_config(current)
        if gate is None:
            continue
        config_path = current / CONFIG_NAME
        if gate.when is not None and not evaluate_when(gate.when, config_path, values):
            skip_dirs.append(current)
            dirnames[:] = []
            continue
        for name, file_gate in gate.files.items():
            if name not in filenames:
                raise InvalidTemplateConfigException(
                    f"{config_path}: files ссылается на отсутствующий файл '{name}'"
                )
            if not evaluate_when(file_gate.when, config_path, values):
                skip_files.append(current / name)
    return frozenset(skip_dirs), frozenset(skip_files)


def _is_pruned(source: Path, skip_dirs: frozenset[Path]) -> bool:
    return any(directory == source or directory in source.parents for directory in skip_dirs)
