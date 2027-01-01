import json
import logging
from base64 import b64decode
from uuid import UUID

import pytest
from nso_logging import MessageLogger, configure_logger


@pytest.mark.parametrize("include_content", [True, False])
def test_message_content_policy(include_content: bool, capsys: pytest.CaptureFixture[str]) -> None:
    logger = logging.Logger("test.messages")
    configure_logger(logger, "DEBUG")
    messages = MessageLogger(logger=logger, include_content=include_content)
    payload = b"full message\nwith binary \xff and escape \x1b"
    messages.sent(UUID(int=1), payload)
    messages.received(UUID(int=2), payload)
    lines = capsys.readouterr().err.splitlines()
    assert len(lines) == 2
    for line, direction in zip(lines, ["sent", "received"], strict=True):
        event = json.loads(line)
        assert event["event"] == "message"
        assert event["direction"] == direction
        assert event["byte_count"] == len(payload)
        assert event["level"] == "INFO"
        assert event["timestamp"].endswith("+00:00")
        if include_content:
            assert b64decode(event["content_base64"]) == payload
        else:
            assert "content_base64" not in event
            assert "full message" not in line


def test_metadata_policy_never_passes_content_to_log_record() -> None:
    records: list[logging.LogRecord] = []

    class Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    logger = logging.Logger("test.capture", logging.DEBUG)
    logger.addHandler(Capture())
    messages = MessageLogger(logger=logger, include_content=False)
    messages.sent(UUID(int=1), b"private-content-marker")
    assert len(records) == 1
    assert "private-content-marker" not in repr(vars(records[0]))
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
