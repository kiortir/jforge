"""Guard: every jforge domain exception inherits ``JForgeException``.

Walking the ``jforge.exceptions`` package: each exception class defined in a
package module must have ``JForgeException`` in its MRO, and every direct
base must itself be a jforge exception — no bare builtins (``Exception``,
``ValueError``, ``RuntimeError``, ...).
"""

import importlib
import inspect
import pkgutil
from typing import cast

from jforge.exceptions import JForgeException

_PACKAGE_NAME = "jforge.exceptions"


def _exception_modules() -> list[str]:
    package = importlib.import_module(_PACKAGE_NAME)
    package_path = cast("list[str]", package.__path__)
    return [_PACKAGE_NAME] + [
        info.name for info in pkgutil.walk_packages(package_path, prefix=f"{_PACKAGE_NAME}.")
    ]


def _defined_exceptions(module_name: str) -> dict[str, type[BaseException]]:
    module = importlib.import_module(module_name)
    contents: dict[str, object] = dict(vars(module))
    return {
        name: obj
        for name, obj in contents.items()
        if inspect.isclass(obj) and issubclass(obj, BaseException) and obj.__module__ == module_name
    }


def _walk_defined_exceptions() -> dict[str, type[BaseException]]:
    found: dict[str, type[BaseException]] = {}
    for module_name in _exception_modules():
        for name, cls in _defined_exceptions(module_name).items():
            found[f"{module_name}.{name}"] = cls
    return found


def test_package_walk_finds_domain_exceptions() -> None:
    """The walk must actually see the package's exceptions (guards the walker)."""
    found = _walk_defined_exceptions()
    assert len(found) >= 30


def test_every_domain_exception_inherits_root_base() -> None:
    for qualified_name, cls in _walk_defined_exceptions().items():
        assert issubclass(cls, JForgeException), f"{qualified_name} must inherit JForgeException"


def test_no_domain_exception_uses_foreign_base() -> None:
    for qualified_name, cls in _walk_defined_exceptions().items():
        if cls is JForgeException:
            continue  # the root base itself inherits builtins.Exception by design
        for base in cls.__bases__:
            assert base.__module__.startswith("jforge."), (
                f"{qualified_name} must not inherit foreign base {base.__name__} "
                f"(from {base.__module__})"
            )
