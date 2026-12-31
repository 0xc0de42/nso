"""Bootstrap checks for the command-line entry point."""

from nso_client.cli import app
from typer.testing import CliRunner


def test_version() -> None:
    result = CliRunner().invoke(app, ["version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == "0.1.0"
