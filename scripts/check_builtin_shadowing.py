"""Guard: forbid functions/methods shadowing builtins.

Ruff A001/A002 catch builtin shadowing in variables and parameters, but A003
only flags a method if the builtin is also referenced inside the same class
(an implementation quirk of ruff). A bare `def list(...)` without an internal
reference passes ruff — so the rule is enforced by this script as the
pre-commit hook `builtin-shadowing`. Mirrors spark-fastapi's policy.
"""

import ast
import builtins
import sys
from pathlib import Path

BUILTIN_NAMES = {name for name in dir(builtins) if not name.startswith("_")}


def find_offenders(root: Path) -> list[str]:
    offenders: list[str] = []
    for path in sorted(root.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and (
                node.name in BUILTIN_NAMES
            ):
                rel = path.relative_to(root.parent)
                offenders.append(f"{rel}:{node.lineno}: def {node.name}()")
    return offenders


def main() -> int:
    root = Path(__file__).resolve().parents[1] / "src"
    offenders = find_offenders(root)
    if offenders:
        _ = sys.stderr.write(
            "Затенение builtins в именах функций/методов:\n" + "\n".join(offenders) + "\n"
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
