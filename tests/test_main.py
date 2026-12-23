from typer.testing import CliRunner

from jforge import main as package_main
from jforge.main import app
from jforge.main import main as module_main


def test_package_reexports_main():
    assert callable(package_main)
    assert package_main is module_main


def test_app_help_succeeds():
    result = CliRunner().invoke(app, ["--help"])
    assert result.exit_code == 0
