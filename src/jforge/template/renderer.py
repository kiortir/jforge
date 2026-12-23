from pathlib import Path

from jinja2 import Environment, StrictUndefined
from jinja2.exceptions import TemplateSyntaxError, UndefinedError

from jforge.exceptions.template import DestinationNotEmptyException, TemplateRenderException

_MANIFEST_NAMES = frozenset(("manifest.yml", "manifest.yaml", "manifest.json"))

_ENV = Environment(undefined=StrictUndefined, keep_trailing_newline=True)


def render_template(template_path: Path, dest: Path, values: dict[str, str]) -> Path:
    template_path = Path(template_path)
    dest = Path(dest)

    if dest.is_dir() and any(dest.iterdir()):
        raise DestinationNotEmptyException(dest)

    if template_path in dest.parents:
        raise TemplateRenderException(
            f"Целевая папка '{dest}' находится внутри папки шаблона '{template_path}'"
        )

    _mkdir(dest)

    for source in template_path.rglob("*"):
        rel = source.relative_to(template_path)
        if source.is_file() and len(rel.parts) == 1 and rel.parts[0] in _MANIFEST_NAMES:
            continue
        target = dest / Path(*(_render_segment(segment, rel, values) for segment in rel.parts))
        if source.is_dir():
            _mkdir(target)
        else:
            _render_file(source, target, rel, values)

    return dest


def _render_segment(segment: str, rel: Path, values: dict[str, str]) -> str:
    try:
        rendered = _ENV.from_string(segment).render(**values)
    except (UndefinedError, TemplateSyntaxError) as exc:
        raise TemplateRenderException(f"Ошибка рендеринга {rel}: {exc.message}") from exc
    if not rendered or "/" in rendered or "\\" in rendered or ".." in rendered:
        raise TemplateRenderException(
            f"Небезопасное имя '{rendered}' из сегмента '{segment}' ({rel})"
        )
    return rendered


def _render_file(source: Path, target: Path, rel: Path, values: dict[str, str]) -> None:
    content = source.read_bytes()
    try:
        rendered = _ENV.from_string(content.decode("utf-8")).render(**values)
        payload = rendered.encode("utf-8")
    except UnicodeDecodeError:
        payload = content
    except (UndefinedError, TemplateSyntaxError) as exc:
        raise TemplateRenderException(f"Ошибка рендеринга {rel}: {exc.message}") from exc

    try:
        target.write_bytes(payload)
    except OSError as exc:
        raise TemplateRenderException(f"Не удалось записать файл {target}: {exc}") from exc


def _mkdir(target: Path) -> None:
    try:
        target.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise TemplateRenderException(f"Не удалось создать папку {target}: {exc}") from exc
