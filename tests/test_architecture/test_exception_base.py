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


def _walk_defined_exceptions() -> dict[str, dict[str, type[BaseException]]]:
    return {module_name: _defined_exceptions(module_name) for module_name in _exception_modules()}


def test_package_walk_finds_domain_exceptions() -> None:
    """The walk must actually see the package's exceptions (guards the walker)."""
    total = sum(len(classes) for classes in _walk_defined_exceptions().values())
    # Floor tracks the inventory (27 after the git-only slimming deleted four
    # repository exceptions); it guards the walker, not the exact count.
    assert total >= 25


def test_every_domain_exception_inherits_root_base() -> None:
    for module_name, classes in _walk_defined_exceptions().items():
        for name, cls in classes.items():
            assert issubclass(cls, JForgeException), (
                f"{module_name}.{name} must inherit JForgeException"
            )


def test_no_domain_exception_uses_foreign_base() -> None:
    for module_name, classes in _walk_defined_exceptions().items():
        for name, cls in classes.items():
            if cls is JForgeException:
                continue  # the root base itself inherits builtins.Exception by design
            for base in cls.__bases__:
                assert base.__module__.startswith("jforge."), (
                    f"{module_name}.{name} must not inherit foreign base {base.__name__} "
                    f"(from {base.__module__})"
                )


def test_every_exception_name_carries_suffix() -> None:
    """Conventions: exception classes end with ``Exception`` (and their modules match)."""
    for module_name, classes in _walk_defined_exceptions().items():
        for name, cls in classes.items():
            if cls is JForgeException:
                continue
            assert cls.__name__.endswith("Exception"), (
                f"{module_name}.{name} must end with the 'Exception' suffix"
            )
            module_leaf = module_name.rsplit(".", 1)[-1]
            assert module_leaf == _snake_case(cls.__name__), (
                f"module leaf '{module_leaf}' must match class name '{cls.__name__}' in snake_case"
            )


def _snake_case(class_name: str) -> str:
    result: list[str] = []
    for index, char in enumerate(class_name):
        prev = class_name[index - 1] if index > 0 else ""
        nxt = class_name[index + 1] if index + 1 < len(class_name) else ""
        starts_word = char.isupper() and (prev.islower() or (prev.isupper() and nxt.islower()))
        if starts_word:
            result.append("_")
        result.append(char.lower())
    return "".join(result)


def test_snake_case_handles_acronym_runs() -> None:
    assert _snake_case("PluginURLException") == "plugin_url_exception"


def test_snake_case_keeps_plain_pascal_case() -> None:
    assert _snake_case("RepositoryNotFoundException") == "repository_not_found_exception"
