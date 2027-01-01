from pathlib import Path

import pytest
from nso_client.startup import config
from nso_protocol.protection import EncryptionMode
from pydantic import ValidationError


@pytest.fixture(autouse=True)
def isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("NSO_CLIENT_ENV", raising=False)


def test_client_precedence(monkeypatch: pytest.MonkeyPatch) -> None:
    Path(".env").write_text("NSO_CLIENT_ENV=dev")
    assert config.load_config().encryption_mode is EncryptionMode.PLAIN
    monkeypatch.setenv("NSO_CLIENT_ENV", "prod")
    monkeypatch.setenv("NSO_CLIENT_TIMEOUT_SECONDS", "500")
    settings = config.load_config(timeout_seconds=3)
    assert settings.encryption_mode is EncryptionMode.ENCRYPTED
    assert settings.timeout_seconds == 3
    assert config.load_config().timeout_seconds == 10


@pytest.mark.parametrize(
    "options",
    [
        config.ClientOptions(server_url="ftp://example.org"),
        config.ClientOptions(timeout_seconds=float("inf")),
        config.ClientOptions(prekey_batch_size=0),
        config.ClientOptions(log_level="unknown"),
    ],
)
def test_invalid_setting(options: config.ClientOptions, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NSO_CLIENT_ENV", "prod")
    with pytest.raises(ValidationError):
        config.load_config(**options)


def test_prod_rejects_plain(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NSO_CLIENT_ENV", "prod")
    (tmp_path / "prod.toml").write_bytes((config.PROFILES / "dev.toml").read_bytes())
    monkeypatch.setattr(config, "PROFILES", tmp_path)
    with pytest.raises(ValidationError, match="ENCRYPTED"):
        config.load_config()


@pytest.mark.parametrize("contents", ["", "log_level='DEBUG'"])
def test_missing_profile_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, contents: str
) -> None:
    monkeypatch.setenv("NSO_CLIENT_ENV", "dev")
    (tmp_path / "dev.toml").write_text(contents)
    monkeypatch.setattr(config, "PROFILES", tmp_path)
    with pytest.raises(ValidationError, match="encryption_mode"):
        config.load_config()


@pytest.mark.parametrize("profile", ["dev", "prod"])
def test_client_profiles_at_application_root(profile: str) -> None:
    path = Path(__file__).resolve().parents[1] / f"{profile}.toml"
    assert path.is_file()
    assert (config.PROFILES / path.name).samefile(path)
