"""Guard: package ``__init__.py`` files under src/ stay re-import-only.

A package facade may contain a module docstring, import statements and an
``__all__`` assignment — nothing else. Any logic found there must live in a
sibling module of the same package.
"""

import ast
from pathlib import Path

_PACKAGE_ROOT = Path(__file__).resolve().parents[2] / "src" / "jforge"

_ALL = "__all__"


def _top_level_violations(source: str) -> list[str]:
    """Return one message per top-level statement that is not a re-import idiom.

    Allowed: a leading docstring, ``import`` / ``from ... import ...``
    statements, and assignments (plain, annotated or augmented) whose targets
    are all ``__all__``.
    """
    tree = ast.parse(source)
    violations: list[str] = []
    for index, node in enumerate(tree.body):
        is_docstring = (
            index == 0
            and isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        )
        is_plain_import = isinstance(node, (ast.Import, ast.ImportFrom))
        is_all_assignment = _targets_all(node)
        if not (is_docstring or is_plain_import or is_all_assignment):
            violations.append(f"line {node.lineno}: {type(node).__name__}")
    return violations


def _targets_all(node: ast.stmt) -> bool:
    """Whether the statement assigns (or augments) only the name ``__all__``."""
    if isinstance(node, ast.Assign):
        targets = node.targets
    elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
        targets = [node.target]
    else:
        return False
    return all(
        isinstance(target, ast.Name) and target.id == _ALL for target in targets
    )


def test_docstring_imports_and_all_are_accepted():
    source = (
        '"""Package facade."""\n'
        "from .loader import ManifestLoader\n"
        "import os.path\n"
        '__all__ = ("ManifestLoader",)\n'
    )
    assert _top_level_violations(source) == []


def test_empty_init_is_accepted():
    assert _top_level_violations("") == []


def test_augmented_all_is_accepted():
    source = "from .loader import ManifestLoader\n__all__ = ()\n__all__ += (\"ManifestLoader\",)\n"
    assert _top_level_violations(source) == []


def test_class_definition_is_rejected():
    source = "from .loader import ManifestLoader\n\nclass Loader: ...\n"
    violations = _top_level_violations(source)
    assert len(violations) == 1
    assert "line 3" in violations[0]
    assert "ClassDef" in violations[0]


def test_function_definition_is_rejected():
    violations = _top_level_violations("def helper(): ...\n")
    assert len(violations) == 1
    assert "line 1" in violations[0]
    assert "FunctionDef" in violations[0]


def test_conditional_import_is_rejected():
    source = "import sys\n\nif sys.version_info >= (3, 14):\n    import json\n"
    violations = _top_level_violations(source)
    assert len(violations) == 1
    assert "If" in violations[0]


def test_side_effect_call_is_rejected():
    violations = _top_level_violations("print('side effect')\n")
    assert len(violations) == 1
    assert "Expr" in violations[0]


def test_assignment_to_other_name_is_rejected():
    violations = _top_level_violations("loader = None\n")
    assert len(violations) == 1
    assert "Assign" in violations[0]


def test_src_init_files_contain_only_reimports():
    offenders = {}
    for init_file in sorted(_PACKAGE_ROOT.rglob("__init__.py")):
        reasons = _top_level_violations(init_file.read_text(encoding="utf-8"))
        if reasons:
            key = init_file.relative_to(_PACKAGE_ROOT.parent).as_posix()
            offenders[key] = reasons
    assert not offenders, (
        "Package __init__.py files must stay re-import-only (docstring, "
        f"imports, __all__); move logic to a sibling module: {offenders}"
    )
