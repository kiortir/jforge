"""Architecture contract checks via import-linter.

Runs the same contract core as the ``lint-imports`` CLI inside the normal
pytest run. Caching is disabled for determinism: a fresh import graph is
built every run.
"""

from pathlib import Path

from importlinter import configuration
from importlinter.application.use_cases import lint_imports

# The lint_imports use case expects the application's dependency container
# to be configured first; the CLI does this at startup, we do it explicitly.
configuration.configure()

# Locate pyproject.toml relative to this file so the check does not depend
# on the process working directory (and cannot pick up a foreign config).
_PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"


def test_import_contracts_kept():
    assert lint_imports(config_filename=str(_PYPROJECT), cache_dir=None) is True


def test_all_subpackages_are_regular_packages():
    """Every directory with .py files under src/jforge must be a regular package.

    Grimp (and therefore import-linter) does not traverse implicit namespace
    packages, so a missing ``__init__.py`` silently excludes that subtree from
    the architecture contract.
    """
    package_root = Path(__file__).resolve().parents[2] / "src" / "jforge"
    offenders = sorted(
        str(directory.relative_to(package_root.parent))
        for directory in package_root.rglob("*")
        if directory.is_dir()
        and any(directory.rglob("*.py"))
        and not (directory / "__init__.py").is_file()
    )
    assert not offenders, (
        f"Directories missing __init__.py (invisible to import-linter): {offenders}"
    )
