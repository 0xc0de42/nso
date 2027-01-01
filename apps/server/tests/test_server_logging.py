import logging
from collections.abc import Iterator
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest
from nso_server.startup import config
from pydantic import ValidationError


@pytest.fixture(autouse=True)
def isolated_logger(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
    monkeypatch.chdir(tmp_path)
    logger = logging.Logger("nso.server")
    monkeypatch.setattr(config, "_LOGGER", logger)
    yield
    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()


def test_shared_logger_and_profile_level(capsys: pytest.CaptureFixture[str]) -> None:
    root_handlers = logging.getLogger().handlers[:]
    root_level = logging.getLogger().level
    first = config.load_runtime_config(["--env", "dev"])
    second = config.load_runtime_config(["--env", "dev"])
    assert first.logger is second.logger
    assert first.logger.level == logging.DEBUG
    assert len(first.logger.handlers) == 1
    first.logger.info("one message")
    assert capsys.readouterr().err.count("one message") == 1
    third = config.load_runtime_config(["--env", "prod"])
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
        config.load_runtime_config(["--env", "prod"])
    assert config._LOGGER.handlers == []


def test_failed_reload_preserves_existing_logger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = config.load_runtime_config(["--env", "dev"])
    handlers = runtime.logger.handlers[:]
    (tmp_path / "prod.toml").write_text("log_level='invalid'")
    monkeypatch.setattr(config, "PROFILE_DIR", tmp_path)

    with pytest.raises(ValidationError):
        config.load_runtime_config(["--env", "prod"])

    assert runtime.logger.handlers == handlers
    assert runtime.logger.level == logging.DEBUG
    assert runtime.settings.environment.value == "dev"


def test_concurrent_initialization_reuses_one_handler() -> None:
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = [executor.submit(config.load_runtime_config, ["--env", "dev"]) for _ in range(8)]
        runtimes = [future.result() for future in futures]

    assert all(runtime.logger is runtimes[0].logger for runtime in runtimes)
    assert len(runtimes[0].logger.handlers) == 1
