"""Shared application logging and explicit client message-content policy."""

import json
import logging
from base64 import b64encode
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal, Optional, Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class _MessageEvent:
    direction: Literal["sent", "received"]
    message_id: UUID
    byte_count: int
    content: Optional[bytes] = field(repr=False)


@dataclass(frozen=True, slots=True)
class RelayEvent:
    """Allowlisted metadata for successful relay operations."""

    event: Literal["device_registered", "bundle_claimed", "message_queued", "mailbox_drained"]
    message_id: Optional[UUID] = None
    byte_count: Optional[int] = None
    message_count: Optional[int] = None


@dataclass(frozen=True, slots=True)
class RequestEvent:
    """Only use the registered endpoint name, never the raw request path."""

    endpoint: str
    status: int


@dataclass(frozen=True, slots=True)
class _FrameworkEvent:
    source: Literal["flask", "werkzeug"]


class ApplicationLogger(Protocol):
    """Operations used by application code after startup."""

    def info(self, msg: str | RelayEvent | RequestEvent | _MessageEvent, /) -> None: ...

    def log(self, level: int, msg: _FrameworkEvent, /) -> None: ...


def get_logger(name: Literal["nso.client", "nso.server"]) -> logging.Logger:
    """Look up the process-owned logger without configuring handlers."""
    return logging.getLogger(name)


class JsonFormatter(logging.Formatter):
    """Emit single-line JSON, without arbitrary extras or exception input values."""

    def format(self, record: logging.LogRecord) -> str:
        event: dict[str, object] = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
        }
        if isinstance(record.msg, _MessageEvent):
            message = record.msg
            event.update(
                event="message",
                direction=message.direction,
                message_id=str(message.message_id),
                byte_count=message.byte_count,
            )
            if message.content is not None:
                event["content"] = message.content.decode("utf-8", errors="backslashreplace")
                event["content_base64"] = b64encode(message.content).decode("ascii")
        elif isinstance(record.msg, RequestEvent):
            event.update(
                event="http_request", endpoint=record.msg.endpoint, status=record.msg.status
            )
        elif isinstance(record.msg, _FrameworkEvent):
            event.update(event="framework", source=record.msg.source)
        elif isinstance(record.msg, RelayEvent):
            relay = record.msg
            event["event"] = relay.event
            if relay.message_id is not None:
                event["message_id"] = str(relay.message_id)
            if relay.byte_count is not None:
                event["byte_count"] = relay.byte_count
            if relay.message_count is not None:
                event["message_count"] = relay.message_count
        else:
            event["message"] = record.getMessage()
        return json.dumps(event, ensure_ascii=True)


def configure_logger(logger: logging.Logger, level: str) -> logging.Logger:
    """Configure during startup, before workers begin using the logger.

    Sequential calls reuse the handler and update the level. Concurrent setup
    and reconfiguration while workers are running are unsupported.
    """
    logger.setLevel(level)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
    logger.propagate = False
    return logger


@dataclass(frozen=True, slots=True)
class MessageLogger:
    """Client-only message events. Content is permitted only for plain debugging.

    The caller supplies this policy from validated encryption settings. Use the
    active runtime's instance, as the policy belongs to that runtime selection.
    Metadata mode discards content before creating a LogRecord, at every level.
    """

    logger: ApplicationLogger = field(repr=False, compare=False)
    include_content: bool

    def sent(self, message_id: UUID, payload: bytes) -> None:
        self._log("sent", message_id, payload)

    def received(self, message_id: UUID, payload: bytes) -> None:
        self._log("received", message_id, payload)

    def _log(
        self, direction: Literal["sent", "received"], message_id: UUID, payload: bytes
    ) -> None:
        self.logger.info(
            _MessageEvent(
                direction=direction,
                message_id=message_id,
                byte_count=len(payload),
                content=payload if self.include_content else None,
            )
        )


class _FrameworkHandler(logging.Handler):
    """Forward severity and source only. Never format untrusted framework text."""

    def __init__(self, logger: ApplicationLogger, source: Literal["flask", "werkzeug"]) -> None:
        super().__init__(level=logging.WARNING)
        self._target = logger
        self._event = _FrameworkEvent(source)

    def emit(self, record: logging.LogRecord) -> None:
        self._target.log(record.levelno, self._event)


def flask_logger(logger: ApplicationLogger) -> logging.Logger:
    """Give each Flask app an isolated logger without Flask's default handler."""
    framework = logging.Logger("flask", level=logging.WARNING)
    framework.propagate = False
    framework.addHandler(_FrameworkHandler(logger, "flask"))
    return framework


@contextmanager
def werkzeug_logging(logger: ApplicationLogger) -> Iterator[None]:
    """Own Werkzeug output for the lifetime of the development server."""
    framework = logging.getLogger("werkzeug")
    previous = framework.handlers, framework.propagate, framework.level
    handler = _FrameworkHandler(logger, "werkzeug")
    framework.handlers = [handler]
    framework.propagate = False
    framework.setLevel(logging.WARNING)
    try:
        yield
    finally:
        framework.handlers, framework.propagate, level = previous
        framework.setLevel(level)
        handler.close()


def silence_http_diagnostics() -> None:
    """Keep HTTPX URLs and HTTP Core debug details out of application and root logs."""
    for name in ("httpx", "httpcore"):
        library = logging.getLogger(name)
        library.setLevel(logging.CRITICAL + 1)
        library.propagate = False
        if not library.handlers:
            library.addHandler(logging.NullHandler())
