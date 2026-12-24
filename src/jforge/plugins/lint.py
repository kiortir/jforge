"""Static AST lint for template plugins.

This is a guardrail, not a security boundary: the real boundary is the
sandboxed plugin engine. The lint only rejects obviously dangerous code
before a plugin is ever allowed to execute.
"""

import ast
import re
from pathlib import Path

from jforge.exceptions.plugins import PluginLintException

_ALLOWED_MODULES: frozenset[str] = frozenset(
    {
        "math",
        "re",
        "json",
        "string",
        "textwrap",
        "datetime",
        "hashlib",
        "base64",
        "secrets",
        "random",
        "decimal",
        "statistics",
        "collections",
        "itertools",
        "functools",
        "operator",
        "typing",
        "dataclasses",
        "enum",
        "uuid",
        "time",
        "io",
        "pathlib",
        "csv",
        "urllib.parse",
        "urllib.request",
        "http",
        "email",
        "socket",
        "ssl",
        "xml.etree.ElementTree",
    }
)

_FORBIDDEN_CALLS: frozenset[str] = frozenset(
    {
        "eval",
        "exec",
        "compile",
        "__import__",
        "globals",
        "locals",
        "vars",
        "dir",
        "breakpoint",
        "input",
    }
)

_DUNDER_STRING_PATTERN = re.compile(r"__\w+__")

_RELATIVE_IMPORT_DESCRIPTION = "относительный импорт"


def _is_allowed_module(name: str) -> bool:
    """Check an imported dotted module name against the allowlist.

    Both the full dotted name and its top-level segment are accepted, so
    ``urllib.parse`` matches its dedicated entry while ``urllib`` alone
    does not.
    """
    return name in _ALLOWED_MODULES or name.split(".")[0] in _ALLOWED_MODULES


class _PluginLintVisitor(ast.NodeVisitor):
    """Collect every guardrail violation found in a plugin's AST."""

    def __init__(self) -> None:
        self.violations: list[tuple[int, str]] = []

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if not _is_allowed_module(alias.name):
                self.violations.append((node.lineno, f"импорт '{alias.name}'"))
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.level > 0:
            self.violations.append((node.lineno, _RELATIVE_IMPORT_DESCRIPTION))
        elif node.module is not None and not _is_allowed_module(node.module):
            self.violations.append((node.lineno, f"импорт '{node.module}'"))
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if node.attr.startswith("_"):
            self.violations.append((node.lineno, f"доступ к атрибуту '{node.attr}'"))
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        if isinstance(node.func, ast.Name) and node.func.id in _FORBIDDEN_CALLS:
            self.violations.append((node.lineno, f"вызов '{node.func.id}'"))
        self.generic_visit(node)

    def visit_Constant(self, node: ast.Constant) -> None:
        if isinstance(node.value, str) and _DUNDER_STRING_PATTERN.fullmatch(node.value):
            self.violations.append(
                (node.lineno, f"строковая константа '{node.value}'")
            )
        self.generic_visit(node)


def lint_plugin(path: Path) -> None:
    """Lint a plugin file and raise once if any guardrail rule is broken.

    All violations are collected and reported together: the exception
    message contains one ``"{path.name}:{lineno}: запрещено в плагине:
    {что}"`` line per violation, joined by newlines.
    """
    try:
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise PluginLintException(
            f"{path.name}: файл плагина не читается: {error}"
        ) from error
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        raise PluginLintException(
            f"{path.name}:{error.lineno or 0}: синтаксическая ошибка: {error.msg}"
        ) from error

    visitor = _PluginLintVisitor()
    visitor.visit(tree)

    if visitor.violations:
        lines = [
            f"{path.name}:{lineno}: запрещено в плагине: {description}"
            for lineno, description in visitor.violations
        ]
        raise PluginLintException("\n".join(lines))
