import json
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
    assert isinstance(first.logger, logging.Logger)
    assert first.logger is second.logger
    assert first.logger.level == logging.DEBUG
    assert len(first.logger.handlers) == 1
    first.logger.info("one message")
    assert capsys.readouterr().err.count("one message") == 1
    third = config.load_runtime_config(["--env", "prod"])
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
        config.load_runtime_config(["--env", "prod"])
    assert config._LOGGER.handlers == []


def test_failed_reload_preserves_existing_logger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = config.load_runtime_config(["--env", "dev"])
    assert isinstance(runtime.logger, logging.Logger)
    handlers = runtime.logger.handlers[:]
    (tmp_path / "prod.toml").write_text("log_level='invalid'")
    monkeypatch.setattr(config, "PROFILE_DIR", tmp_path)

    with pytest.raises(ValidationError):
        config.load_runtime_config(["--env", "prod"])

    assert runtime.logger.handlers == handlers
    assert runtime.logger.level == logging.DEBUG
    assert runtime.settings.environment.value == "dev"


def test_access_and_framework_logs_exclude_request_data(capsys: pytest.CaptureFixture[str]) -> None:
    from nso_server.main import create_app
    from nso_server.repository import InMemoryRelayRepository

    runtime = config.load_runtime_config(["--env", "dev"])
    app = create_app(InMemoryRelayRepository(max_mailbox_size=1), runtime.logger)

    @app.get("/failure/<marker>")
    def failure(marker: str) -> str:
        raise RuntimeError(f"private-exception {marker}")

    client = app.test_client()
    assert (
        client.post(
            "/v1/messages/private-user/drain?token=private-query", data=b"private-body"
        ).status_code
        == 404
    )
    assert client.get("/private-path").status_code == 404
    assert client.get("/failure/private-marker").status_code == 500
    output = capsys.readouterr().err
    assert "private-" not in output
    records = [json.loads(line) for line in output.splitlines()]
    assert [event["status"] for event in records if event["event"] == "http_request"] == [
        404,
        404,
        500,
    ]
    assert records[0]["endpoint"] == "relay.drain_messages"
    assert records[1]["endpoint"] == "unmatched"
    errors = [event for event in records if event["level"] == "ERROR"]
    assert len(errors) == 1
    assert errors[0]["source"] == "flask"


def test_server_run_filters_werkzeug_and_restores_handlers(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from unittest.mock import patch

    from nso_server.main import main

    werkzeug = logging.getLogger("werkzeug")
    original = (werkzeug.handlers[:], werkzeug.propagate, werkzeug.level)

    def serve(**kwargs: object) -> None:
        werkzeug.info("POST /v1/messages/private-user/drain")
        werkzeug.error("private-error")

    with patch("flask.Flask.run", side_effect=serve):
        main(["--env", "dev"])
    assert (werkzeug.handlers, werkzeug.propagate, werkzeug.level) == original
    output = capsys.readouterr().err
    assert "private-" not in output
    records = [json.loads(line) for line in output.splitlines()]
    assert len(records) == 2
    assert records[1]["source"] == "werkzeug"
    assert records[1]["level"] == "ERROR"
