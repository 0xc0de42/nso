from pathlib import Path

import pytest
from nso_client.cli import app
from nso_client.env import ClientSettings
from typer.testing import CliRunner

CLIENT = {
    "NSO_CLIENT_SERVER_URL": "http://localhost:9000",
    "NSO_CLIENT_TIMEOUT_SECONDS": "4",
    "NSO_CLIENT_LOG_LEVEL": "DEBUG",
    "NSO_CLIENT_PREKEY_BATCH_SIZE": "8",
}


@pytest.fixture(autouse=True)
def configure_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    for name, value in CLIENT.items():
        monkeypatch.setenv(name, value)


def test_client_precedence(monkeypatch: pytest.MonkeyPatch) -> None:
    Path(".env").write_text("NSO_CLIENT_TIMEOUT_SECONDS=9\nNSO_CLIENT_LOG_LEVEL=INFO\n")
    monkeypatch.delenv("NSO_CLIENT_LOG_LEVEL")
    settings = ClientSettings.load().unwrap()
    assert settings.timeout_seconds == 4
    assert settings.log_level == "INFO"


@pytest.mark.parametrize("name", CLIENT)
def test_missing_client_setting(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(name)
    result = CliRunner().invoke(app, ["version"])
    assert result.exit_code != 0
    assert name in result.output
    assert "0.1.0" not in result.output


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("NSO_CLIENT_SERVER_URL", "ftp://example.org"),
        ("NSO_CLIENT_TIMEOUT_SECONDS", "-5"),
        ("NSO_CLIENT_TIMEOUT_SECONDS", "inf"),
        ("NSO_CLIENT_PREKEY_BATCH_SIZE", "-1"),
        ("NSO_CLIENT_LOG_LEVEL", "unknown"),
    ],
)
def test_invalid_client_setting(name: str, value: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(name, value)
    result = CliRunner().invoke(app, ["version"])
    assert result.exit_code != 0
    assert name in result.output
    assert value not in result.output


def test_workspace_client_only(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in CLIENT:
        monkeypatch.delenv(name)
    directory = Path("apps/client")
    directory.mkdir(parents=True)
    sample = Path(__file__).resolve().parents[1] / ".env.example"
    (directory / ".env").write_bytes(sample.read_bytes())
    assert CliRunner().invoke(app, ["version"]).exit_code == 0
    (directory / ".env").rename(".env")
    assert CliRunner().invoke(app, ["version"]).exit_code != 0


def test_client_collects_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NSO_CLIENT_SERVER_URL")
    monkeypatch.setenv("NSO_CLIENT_LOG_LEVEL", "not-a-level")
    assert len(ClientSettings.load().unwrap_err()) == 2
    result = CliRunner().invoke(app, ["version"])
    assert result.exit_code == 2
    assert "NSO_CLIENT_SERVER_URL" in result.output
    assert "NSO_CLIENT_LOG_LEVEL" in result.output
    assert "not-a-level" not in result.output


def test_unreadable_client_env() -> None:
    Path(".env").write_bytes(b"\xff")
    result = CliRunner().invoke(app, ["version"])
    assert result.exit_code == 2
    assert "read" in result.output
