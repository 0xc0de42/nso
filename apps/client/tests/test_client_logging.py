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
    logger = logging.Logger("nso.client")
    monkeypatch.setattr(config, "_LOGGER", logger)
    yield
    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()


def test_shared_logger_and_profile_level(capsys: pytest.CaptureFixture[str]) -> None:
    root_handlers = logging.getLogger().handlers[:]
    root_level = logging.getLogger().level
    first = config.load_runtime_config(profile=Profile.DEV)
    second = config.load_runtime_config(profile=Profile.DEV)
    assert first.logger is second.logger
    assert first.logger.level == logging.DEBUG
    assert len(first.logger.handlers) == 1
    first.logger.info("one message")
    assert capsys.readouterr().err.count("one message") == 1
    third = config.load_runtime_config(profile=Profile.PROD)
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
