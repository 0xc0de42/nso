"""Bootstrap checks for the command-line entry point."""

from typer.testing import CliRunner

from nso_client.cli import app


def test_version() -> None:
    result = CliRunner().invoke(app, ["version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == "0.1.0"


def test_chat_command_available() -> None:
    result = CliRunner().invoke(app, ["chat", "--help"])
    assert result.exit_code == 0
    assert "--user" in typer_style_free(result.stdout)


def typer_style_free(value: str) -> str:
    # Prevent Rich's ANSI formatting from obscuring the command flag in CI.
    import re

    return re.sub(r"\x1b\[[0-9;]*m", "", value)
