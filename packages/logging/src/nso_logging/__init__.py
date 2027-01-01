"""Shared application logging and explicit client message-content policy."""

import json
import logging
from base64 import b64encode
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal, Optional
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

    logger: logging.Logger = field(repr=False, compare=False)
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
