import logging
from collections.abc import Iterator
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest
from nso_client.startup import config
from nso_client.startup.env import Profile
from pydantic import ValidationError


@pytest.fixture(autouse=True)
def isolated_logger(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("NSO_CLIENT_PREKEY_BATCH_SIZE", "1000")
    logger = logging.Logger("nso.client")
    monkeypatch.setattr(config, "_LOGGER", logger)
    libraries = [logging.getLogger(name) for name in ("httpx", "httpcore")]
    previous = [(lib.handlers[:], lib.propagate, lib.level) for lib in libraries]
    yield
    for lib, (handlers, propagate, level) in zip(libraries, previous, strict=True):
        for handler in lib.handlers[:]:
            if handler not in handlers:
                lib.removeHandler(handler)
                handler.close()
        lib.propagate = propagate
        lib.setLevel(level)
    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()


def test_shared_logger_and_profile_level(capsys: pytest.CaptureFixture[str]) -> None:
    root_handlers = logging.getLogger().handlers[:]
    root_level = logging.getLogger().level
    first = config.load_runtime_config(profile=Profile.DEV)
    second = config.load_runtime_config(profile=Profile.DEV)
    assert isinstance(first.logger, logging.Logger)
    assert first.logger is second.logger
    assert first.logger.level == logging.DEBUG
    assert len(first.logger.handlers) == 1
    first.logger.info("one message")
    assert capsys.readouterr().err.count("one message") == 1
    third = config.load_runtime_config(profile=Profile.PROD)
    assert isinstance(third.logger, logging.Logger)
    assert third.logger is first.logger
    assert third.logger.level == logging.INFO
    assert logging.getLogger().handlers == root_handlers
    assert logging.getLogger().level == root_level
    assert "logger=" not in repr(first)
    with pytest.raises(FrozenInstanceError):
        first.settings = third.settings  # type: ignore[misc]


def test_invalid_settings_do_not_initialize_logger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "prod.toml").write_text("log_level='invalid'")
    monkeypatch.setattr(config, "PROFILE_DIR", tmp_path)
    with pytest.raises(ValidationError):
        config.load_runtime_config(profile=Profile.PROD)
    assert config._LOGGER.handlers == []


@pytest.mark.parametrize("profile", [Profile.DEV, Profile.PROD])
def test_runtime_selects_message_logging_policy(
    profile: Profile, capsys: pytest.CaptureFixture[str]
) -> None:
    import json
    from base64 import b64decode
    from uuid import UUID

    runtime = config.load_runtime_config(profile)
    runtime.messages.sent(UUID(int=1), b"complete message")
    event = json.loads(capsys.readouterr().err)
    if profile == Profile.DEV:
        assert b64decode(event["content_base64"]) == b"complete message"
    else:
        assert "content_base64" not in event
    assert runtime.messages.logger is runtime.logger


def test_encrypted_dev_profile_never_logs_content(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import json
    from uuid import UUID

    profile = (config.PROFILE_DIR / "dev.toml").read_text().replace("PLAIN", "ENCRYPTED")
    (tmp_path / "dev.toml").write_text(profile)
    monkeypatch.setattr(config, "PROFILE_DIR", tmp_path)
    runtime = config.load_runtime_config(Profile.DEV)
    assert isinstance(runtime.logger, logging.Logger)
    assert runtime.logger.level == logging.DEBUG
    runtime.messages.received(UUID(int=1), b"private-content-marker")
    output = capsys.readouterr().err
    assert "content" not in json.loads(output)
    assert "content_base64" not in json.loads(output)
    assert "private-content-marker" not in output


def test_invalid_batch_does_not_initialize_logger(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NSO_CLIENT_PREKEY_BATCH_SIZE", "0")
    with pytest.raises(ValidationError):
        config.load_runtime_config()
    assert config._LOGGER.handlers == []


def test_http_diagnostics_stay_silent_at_debug(
    caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    with caplog.at_level(logging.DEBUG):
        config.load_runtime_config(Profile.DEV)
        logging.getLogger("httpx").info("GET /private-url")
        logging.getLogger("httpcore.connection").debug("private-host")
        logging.getLogger("httpcore.http11").warning("private-headers")
        logging.getLogger("unrelated").info("still visible")
    assert "private-" not in caplog.text + capsys.readouterr().err
    assert "still visible" in caplog.text
