"""Interactive commands for local and encrypted conversations."""

import typer
from nso_contracts.errors import ErrorResponse
from nso_protocol.encryption import EncryptionError
from nso_protocol.keys import BundleGenerationError

from nso_client.messaging import ChatService, MessagingError
from nso_client.relay_api import RelayError

COMMANDS = "register <user> | send <peer> <text> | recv | quit"


def report_error(
    error: MessagingError | RelayError | EncryptionError | BundleGenerationError,
) -> None:
    """Show only public diagnostics. Never repeat a failed relay operation."""
    if isinstance(error, RelayError):
        if error.outcome_unknown:
            message = "Relay outcome unknown. The operation may have completed."
        elif error.relay_code is not None:
            message = ErrorResponse.from_code(error.relay_code).message
        else:
            message = "Relay request failed."
    elif isinstance(error, MessagingError):
        message = {
            MessagingError.WRONG_IDENTITY: "Register the user named in this identity profile.",
            MessagingError.SELF_SEND: "Choose a different recipient.",
            MessagingError.RESTART_REQUIRED: "Session stopped. Restart with a fresh relay.",
            MessagingError.NOT_REGISTERED: "Register first with register <user>.",
            MessagingError.ALREADY_REGISTERED: "Already registered in this client.",
            MessagingError.INVALID_USER: "Use letters A-Z, a-z, digits, underscores or hyphens.",
            MessagingError.EMPTY_MESSAGE: "Enter a message.",
            MessagingError.LOCAL_RELAY_REQUIRED: "Plain chat requires a local relay.",
        }[error]
    elif isinstance(error, BundleGenerationError):
        message = "Could not generate a public key bundle."
    elif error is EncryptionError.INVALID_IDENTITY:
        message = "Invalid or missing identity. Run init-identity and use its profile directory."
    elif error is EncryptionError.AUTHENTICATION_FAILED:
        message = "Authentication failed. No content released."
    elif error is EncryptionError.UNAVAILABLE:
        message = "Encrypted chat is unavailable. Use dev only for synthetic local tests."
    else:
        message = "Message processing failed."
    typer.echo(message, err=True)


def _display(payload: bytes) -> str:
    """Keep untrusted terminal controls and invalid UTF-8 visible as escapes."""
    text = payload.decode("utf-8", errors="backslashreplace")
    return "".join(char if char.isprintable() else ascii(char)[1:-1] for char in text)


def dispatch(service: ChatService, line: str) -> bool:
    """Run one command. Return False only for an explicit quit."""
    match line.split(maxsplit=2):
        case ["quit"]:
            return False
        case []:
            pass
        case ["register", user]:
            registration = service.register(user)
            if registration.is_err:
                report_error(registration.unwrap_err())
            else:
                typer.echo(f"Registered {user} ({registration.unwrap().device_id})")
        case ["send", peer, text]:
            receipt = service.send(peer, text.encode("utf-8"))
            if receipt.is_err:
                report_error(receipt.unwrap_err())
            else:
                typer.echo(f"Queued {receipt.unwrap().message_id}")
        case ["recv"]:
            result = service.receive()
            if result.is_err:
                report_error(result.unwrap_err())
                if result.unwrap_err() is EncryptionError.AUTHENTICATION_FAILED:
                    typer.echo("Drained batch lost. Restart affected conversations.", err=True)
            else:
                batch = result.unwrap()
                if not batch:
                    typer.echo("Inbox empty")
                for message in batch:
                    typer.echo(f"{message.sender_id}: {_display(message.payload)}")
        case _:
            typer.echo(f"Usage: {COMMANDS}", err=True)
    return True
