"""Architecture contract checks via import-linter.

Runs the same contract core as the ``lint-imports`` CLI inside the normal
pytest run. Caching is disabled for determinism: a fresh import graph is
built every run.
"""

from importlinter import configuration
from importlinter.application.use_cases import lint_imports

# The lint_imports use case expects the application's dependency container
# to be configured first; the CLI does this at startup, we do it explicitly.
configuration.configure()


def test_import_contracts_kept():
    assert lint_imports(cache_dir=None) is True
