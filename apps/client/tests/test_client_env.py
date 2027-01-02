from pathlib import Path

import pytest
from nso_client.startup import config
from nso_client.startup.env import Profile
from nso_protocol.encryption import EncryptionMode
from pydantic import ValidationError


@pytest.fixture(autouse=True)
def isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("NSO_CLIENT_ENV", raising=False)
    monkeypatch.setenv("NSO_CLIENT_PREKEY_BATCH_SIZE", "1000")


def test_client_precedence(monkeypatch: pytest.MonkeyPatch) -> None:
    Path(".env").write_text("NSO_CLIENT_ENV=dev")
    assert config.load_config().environment is Profile.DEV
    monkeypatch.setenv("NSO_CLIENT_ENV", "prod")
    monkeypatch.setenv("NSO_CLIENT_TIMEOUT_SECONDS", "500")
    settings = config.load_config()
    assert settings.encryption_mode is EncryptionMode.ENCRYPTED
    assert settings.timeout_seconds == 10
    assert settings.log_level == "INFO"


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("server_url", "ftp://example.org"),
        ("timeout_seconds", float("inf")),
        ("max_response_bytes", 0),
        ("max_response_bytes", 1023),
        ("server_url", "http://relay/?redirect=true"),
        ("server_url", "http://relay/#fragment"),
        ("prekey_batch_size", 0),
        ("log_level", "unknown"),
        ("encryption_mode", "PLAIN"),
    ],
)
def test_invalid_prod_setting(key: str, value: object) -> None:
    settings = {**config.load_config().model_dump(), "identity": None}
    config.ClientSettings.model_validate(settings)
    with pytest.raises(ValidationError):
        config.ClientSettings.model_validate({**settings, key: value})


@pytest.mark.parametrize("empty_file", [True, False])
def test_omitted_selector_uses_prod(empty_file: bool) -> None:
    if empty_file:
        Path(".env").touch()
    settings = config.load_config()
    assert settings.environment == "prod"
    assert settings.encryption_mode is EncryptionMode.ENCRYPTED


def test_explicit_profile_has_highest_priority(monkeypatch: pytest.MonkeyPatch) -> None:
    Path(".env").write_text("NSO_CLIENT_ENV=prod")
    monkeypatch.setenv("NSO_CLIENT_ENV", "prod")
    settings = config.load_config(profile=Profile.DEV)
    assert settings.environment == "dev"
    assert settings.encryption_mode is EncryptionMode.ENCRYPTED


def test_no_client_settings_have_field_defaults() -> None:
    assert all(field.is_required() for field in config.ClientSettings.model_fields.values())


def test_client_settings_are_immutable() -> None:
    with pytest.raises(ValidationError):
        setattr(config.load_config(), "log_level", "DEBUG")  # noqa: B010


def test_reject_setting_in_env_file() -> None:
    Path(".env").write_text("NSO_CLIENT_ENV=dev\nNSO_CLIENT_TIMEOUT_SECONDS=50\n")
    with pytest.raises(ValidationError):
        config.load_config()


@pytest.mark.parametrize("contents", ["", "[", "log_level='INFO'", "secret='private-marker'"])
def test_invalid_profile_stops_startup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, contents: str
) -> None:
    from nso_client import main

    (tmp_path / "prod.toml").write_text(contents)
    monkeypatch.setattr(config, "PROFILE_DIR", tmp_path)
    monkeypatch.setattr("sys.argv", ["nso-client", "version"])
    with pytest.raises(SystemExit) as error:
        main.main()
    assert error.value.code == 2


def test_missing_profile_is_explicit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "PROFILE_DIR", tmp_path)
    with pytest.raises(FileNotFoundError):
        config.load_config()


@pytest.mark.parametrize("profile", [Profile.DEV, Profile.PROD])
def test_batch_env_precedence(profile: Profile, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NSO_CLIENT_PREKEY_BATCH_SIZE")
    Path(".env").write_text("NSO_CLIENT_PREKEY_BATCH_SIZE=1000")
    assert config.load_config(profile).prekey_batch_size == 1000
    monkeypatch.setenv("NSO_CLIENT_PREKEY_BATCH_SIZE", "23")
    assert config.load_config(profile).prekey_batch_size == 23


@pytest.mark.parametrize("value", ["", "0", "-1", "1.5", "invalid", "true"])
@pytest.mark.parametrize("source", ["process", "file"])
def test_invalid_batch_never_falls_back(
    value: str, source: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    if source == "process":
        Path(".env").write_text("NSO_CLIENT_PREKEY_BATCH_SIZE=1000")
        monkeypatch.setenv("NSO_CLIENT_PREKEY_BATCH_SIZE", value)
    else:
        monkeypatch.delenv("NSO_CLIENT_PREKEY_BATCH_SIZE")
        Path(".env").write_text(f"NSO_CLIENT_PREKEY_BATCH_SIZE={value}")
    with pytest.raises(ValidationError):
        config.load_config()


def test_batch_is_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NSO_CLIENT_PREKEY_BATCH_SIZE")
    with pytest.raises(ValidationError) as error:
        config.load_config()
    assert any(item["loc"] == ("prekey_batch_size",) for item in error.value.errors())


def test_batch_in_toml_is_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    contents = (config.PROFILE_DIR / "prod.toml").read_text()
    (tmp_path / "prod.toml").write_text(contents + "\nprekey_batch_size=7\n")
    monkeypatch.setattr(config, "PROFILE_DIR", tmp_path)
    with pytest.raises(ValidationError):
        config.load_config()


def test_example_selects_encrypted_prod(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NSO_CLIENT_PREKEY_BATCH_SIZE")
    example = Path(__file__).resolve().parents[1] / ".env.example"
    Path(".env").write_bytes(example.read_bytes())
    settings = config.load_config()
    assert settings.environment is Profile.PROD
    assert settings.encryption_mode is EncryptionMode.ENCRYPTED
    assert settings.prekey_batch_size == 1000


def test_dev_rejects_plain_chat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    profile = (config.PROFILE_DIR / "dev.toml").read_text().replace("ENCRYPTED", "PLAIN")
    (tmp_path / "dev.toml").write_text(profile)
    monkeypatch.setattr(config, "PROFILE_DIR", tmp_path)
    with pytest.raises(ValidationError):
        config.load_config(profile=Profile.DEV)
