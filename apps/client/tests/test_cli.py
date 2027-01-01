"""Bootstrap checks for the command-line entry point."""

from pathlib import Path

import pytest
from nso_client.cli import app
from typer.testing import CliRunner


def test_version(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    for key in ("SERVER_URL", "TIMEOUT_SECONDS", "LOG_LEVEL", "PREKEY_BATCH_SIZE"):
        monkeypatch.delenv(f"NSO_CLIENT_{key}", raising=False)
    example = Path(__file__).resolve().parents[1] / ".env.example"
    Path(".env").write_bytes(example.read_bytes())
    result = CliRunner().invoke(app, ["version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == "0.1.0"


@pytest.mark.parametrize("flag", ["-h", "--help"])
@pytest.mark.parametrize("args", [[], ["version"]])
def test_help_without_valid_config(
    flag: str, args: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NSO_CLIENT_TIMEOUT_SECONDS", "invalid")
    result = CliRunner().invoke(app, [*args, flag])
    assert result.exit_code == 0
    assert "Usage" in result.output
    assert "version" in result.output
