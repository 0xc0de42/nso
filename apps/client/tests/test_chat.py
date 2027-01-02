"""Scripted local prompt sessions with no network access or process logger setup."""

from unittest.mock import Mock, create_autospec, patch
from uuid import uuid4

import nso_client.main as main
import pytest
from nso_client.messaging import MessagingError, MessagingService, ReceivedMessage
from nso_client.relay_api import RelayError, RelayErrorKind
from nso_client.startup.env import Profile
from nso_contracts.errors import ErrorCode
from nso_contracts.responses import DeviceRegistered, MessageQueued
from option import Err, Ok
from typer.testing import CliRunner


def run_chat(service: Mock, script: str) -> tuple[str, str]:
    with (
        patch("nso_client.main.load_runtime_config") as load,
        patch("nso_client.main.open_messaging") as factory,
    ):
        pool = factory.return_value
        pool.__enter__.return_value = Ok(service)
        result = CliRunner().invoke(main.app, ["--env", "dev", "chat"], input=script)
        assert result.exit_code == 0, result.exception
        load.assert_called_once_with(profile=Profile.DEV)
        factory.assert_called_once_with(load.return_value)
        pool.__exit__.assert_called_once()
        return result.stdout, result.stderr


def test_chat_preserves_message_and_displays_drained_batch_safely() -> None:
    service = create_autospec(MessagingService, instance=True)
    service.register.return_value = Ok(DeviceRegistered(status="registered", device_id=uuid4()))
    service.send.return_value = Ok(MessageQueued(status="queued", message_id=uuid4()))
    service.receive.side_effect = [
        Ok(
            (
                ReceivedMessage(uuid4(), "bob", "hi 🐍".encode()),
                ReceivedMessage(uuid4(), "bob", b"\xff\n\x1b[2J"),
            )
        ),
        Ok(()),
    ]
    out, errors = run_chat(
        service, 'register alice\nsend bob hello  "Bob" 🐍  \nrecv\nrecv\nquit\nrecv\n'
    )
    assert not errors
    service.register.assert_called_once_with("alice")
    service.send.assert_called_once_with("bob", 'hello  "Bob" 🐍  '.encode())
    assert service.receive.call_count == 2
    assert "Registered alice" in out
    assert "Queued" in out
    assert out.index("bob: hi 🐍") < out.index(r"bob: \xff\n\x1b[2J") < out.index("Inbox empty")
    assert "\x1b" not in out


def test_malformed_commands_stay_local_and_do_not_echo_input() -> None:
    service = create_autospec(MessagingService, instance=True)
    out, errors = run_chat(
        service, "\nregister\nregister a b\nsend bob   \nrecv x\nquit x\nprivate-marker\nquit\n"
    )
    assert not service.mock_calls
    assert "private-marker" not in out + errors
    assert "send <peer> <text>" in out + errors


def test_errors_return_to_prompt_without_retry() -> None:
    service = create_autospec(MessagingService, instance=True)
    service.send.side_effect = [
        Err(MessagingError.NOT_REGISTERED),
        Err(RelayError(RelayErrorKind.REJECTED, False, relay_code=ErrorCode.UNKNOWN_USER)),
        Err(RelayError(RelayErrorKind.TRANSPORT, True)),
    ]
    service.register.return_value = Ok(DeviceRegistered(status="registered", device_id=uuid4()))
    service.receive.return_value = Ok(())
    out, errors = run_chat(
        service, "send bob hi\nregister alice\nsend b hi\nsend bob hi\nrecv\nquit\n"
    )
    assert "Register first" in errors
    assert "Unknown user" in errors
    assert "outcome unknown" in errors
    assert service.send.call_count == 3
    assert "Inbox empty" in out


@pytest.mark.parametrize("exception", [EOFError, KeyboardInterrupt])
def test_prompt_exit_closes_pool(exception: type[BaseException]) -> None:
    service = create_autospec(MessagingService, instance=True)
    with patch("builtins.input", side_effect=exception):
        run_chat(service, "")
    assert not service.mock_calls
