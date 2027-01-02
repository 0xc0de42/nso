import json
import logging
from uuid import UUID

import pytest
from nso_logging import MessageLogger, configure_logger


def test_message_content_policy(capsys: pytest.CaptureFixture[str]) -> None:
    logger = logging.Logger("test.messages")
    configure_logger(logger, "DEBUG")
    messages = MessageLogger(logger=logger)
    payload = b"full message\nwith binary \xff and escape \x1b"
    messages.sent(UUID(int=1), len(payload))
    messages.received(UUID(int=2), len(payload))
    lines = capsys.readouterr().err.splitlines()
    assert len(lines) == 2
    for line, direction in zip(lines, ["sent", "received"], strict=True):
        event = json.loads(line)
        assert event["event"] == "message"
        assert event["direction"] == direction
        assert event["byte_count"] == len(payload)
        assert event["level"] == "INFO"
        assert event["timestamp"].endswith("+00:00")
        assert "content_base64" not in event
        assert "content" not in event


def test_metadata_policy_never_passes_content_to_log_record() -> None:
    records: list[logging.LogRecord] = []

    class Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    logger = logging.Logger("test.capture", logging.DEBUG)
    logger.addHandler(Capture())
    messages = MessageLogger(logger=logger)
    messages.sent(UUID(int=1), 42)
    assert len(records) == 1
    assert not hasattr(records[0].msg, "content")
    assert "content_base64" not in repr(vars(records[0]))


def test_setup_reuses_handler_and_does_not_change_root() -> None:
    logger = logging.Logger("test.setup")
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    configure_logger(logger, "DEBUG")
    configure_logger(logger, "INFO")
    assert len(logger.handlers) == 1
    assert logger.level == logging.INFO
    assert not logger.propagate
    assert (root.handlers, root.level) == (handlers, level)


def test_invalid_level_does_not_mutate_logger() -> None:
    logger = logging.Logger("test.invalid")
    with pytest.raises(ValueError):
        configure_logger(logger, "invalid")
    assert logger.handlers == []
