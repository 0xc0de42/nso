"""Relay profile selection and validation."""

from pathlib import Path

import pytest
from nso_server.startup.config import ServerSettings, load_config
from nso_server.startup.env import Profile
from pydantic import ValidationError


def test_precedence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("NSO_SERVER_ENV", raising=False)
    Path(".env").write_text("NSO_SERVER_ENV=dev")
    assert load_config([]).log_level == "DEBUG"
    monkeypatch.setenv("NSO_SERVER_ENV", "prod")
    monkeypatch.setenv("NSO_SERVER_PORT", "9999")
    assert load_config([]).log_level == "INFO"
    assert load_config([]).port == 8000
    settings = load_config(["--env", "dev"])
    assert settings.log_level == "DEBUG"
    with pytest.raises(ValidationError):
        setattr(settings, "port", 9999)  # noqa: B010


@pytest.mark.parametrize("host", ["localhost", "relay-1", "relay.example.", "127.0.0.1", "::1"])
def test_host_formats(host: str) -> None:
    assert (
        ServerSettings(
            max_mailbox_size=2, environment=Profile.DEV, host=host, port=8000, log_level="INFO"
        ).host
        == host
    )


@pytest.mark.parametrize(
    "host",
    ["localhost:80", "999.999.999.999", "123", "bad..host", "bad host", "https://example.org"],
)
def test_invalid_host(host: str) -> None:
    with pytest.raises(ValidationError):
        ServerSettings(
            max_mailbox_size=2, environment=Profile.DEV, host=host, port=8000, log_level="INFO"
        )


@pytest.mark.parametrize("port", [0, 65536])
def test_invalid_port(port: int) -> None:
    with pytest.raises(ValidationError):
        ServerSettings(
            max_mailbox_size=2,
            environment=Profile.DEV,
            host="localhost",
            port=port,
            log_level="DEBUG",
        )


def test_reject_setting_in_env_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    Path(".env").write_text("NSO_SERVER_ENV=dev\nNSO_SERVER_PORT=8010\n")
    with pytest.raises(ValidationError):
        load_config([])


@pytest.mark.parametrize("limit", [False, 0, -1, 1.5, "5"])
def test_invalid_mailbox_size(limit: object) -> None:
    with pytest.raises(ValidationError):
        ServerSettings.model_validate(
            dict(
                environment="dev",
                host="localhost",
                port=8000,
                log_level="INFO",
                max_mailbox_size=limit,
            )
        )
