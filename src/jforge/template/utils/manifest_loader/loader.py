import json
import typing
from pathlib import Path

import yaml

from .exceptions import NoParserFound, ParsingException


class ManifestLoader:
    _PARSERS: typing.ClassVar[dict[str, typing.Callable[[str], typing.Any]]] = {
        ".json": json.loads,
        ".yaml": yaml.safe_load,
        ".yml": yaml.safe_load,
    }

    def __init__(self, fp: Path):
        suffix = fp.suffix
        if suffix not in self._PARSERS:
            raise NoParserFound(f"Не найден парсер для расширения {suffix}")
        self.parse_fn = self._PARSERS[suffix]
        self.fp = fp

    def parse(self):
        try:
            content = self.fp.read_text(encoding="utf-8")
            return self.parse_fn(content)
        except (json.JSONDecodeError, yaml.YAMLError, UnicodeDecodeError) as exc:
            raise ParsingException(f"Ошибка разбора файла {self.fp}") from exc
