"""Interactive single-process messaging terminal."""

import asyncio
import sys
from contextlib import suppress

import httpx
import typer
from prompt_toolkit import PromptSession
from prompt_toolkit.patch_stdout import patch_stdout
from pydantic import ValidationError

from nso_client.client import ChatClient, ReceivedMessage
from nso_client.transport import HttpRelay, RelayClientError
from nso_protocol.crypto import ProtocolError
from nso_protocol.keys import DEFAULT_PREKEY_COUNT, DeviceKeys

app = typer.Typer(
    help="NSO educational encrypted messaging client.", pretty_exceptions_show_locals=False
)
_COMMANDS = "/chat USER  /status  /recv  /help  /quit"


@app.callback()
def cli() -> None:
    """NSO client."""


@app.command()
def version() -> None:
    """Show the client version."""
    typer.echo("0.1.0")


async def display_messages(client: ChatClient) -> None:
    for outcome in await client.poll():
        if isinstance(outcome, ReceivedMessage):
            safe_text = "".join(c if c.isprintable() else repr(c)[1:-1] for c in outcome.text)
            typer.echo(f"{outcome.peer}: {safe_text}")
        else:
            typer.echo(f"Rejected message from {outcome.peer}: {outcome.reason}", err=True)


async def poll_forever(client: ChatClient) -> None:
    while True:
        await asyncio.sleep(0.5)
        try:
            await display_messages(client)
        except RelayClientError as exc:
            typer.echo(f"Polling failed: {exc}", err=True)


async def run_chat(user: str, server: str, peer: str | None, prekeys: int) -> None:
    async with httpx.AsyncClient(base_url=server, timeout=5.0, trust_env=False) as http:
        client = ChatClient(user, DeviceKeys.generate(prekeys), HttpRelay(http))
        await client.register()
        typer.echo(f"{user} registered. Select a peer with /chat USER.")
        typer.echo(_COMMANDS)
        terminal: PromptSession[str] | None = PromptSession() if sys.stdin.isatty() else None
        task = asyncio.create_task(poll_forever(client))
        try:
            with patch_stdout():
                while True:
                    prompt = f"{user} → {peer or '(select peer)'} > "
                    try:
                        line = (
                            await terminal.prompt_async(prompt)
                            if terminal is not None
                            else await asyncio.to_thread(input, prompt)
                        )
                    except (EOFError, KeyboardInterrupt):
                        break
                    if not line.strip():
                        continue
                    if line == "/quit":
                        break
                    if line == "/help":
                        typer.echo(_COMMANDS)
                    elif line.startswith("/chat "):
                        peer = line.removeprefix("/chat ").strip()
                        typer.echo(f"Conversation: {peer}")
                    elif line == "/status":
                        state = client.status(peer or "")
                        typer.echo(
                            f"Session: {state}" if state is not None else "No active session"
                        )
                        typer.echo("Peer identity has not been independently verified.")
                    elif line == "/recv":
                        await display_messages(client)
                    elif line.startswith("/"):
                        typer.echo(_COMMANDS)
                    elif peer is None:
                        typer.echo("Select a peer with /chat USER.", err=True)
                    else:
                        try:
                            await client.send(peer, line)
                            typer.echo("Sent (encrypted).")
                        except (RelayClientError, ProtocolError, ValidationError) as exc:
                            typer.echo(f"Send failed: {exc}", err=True)
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


@app.command()
def chat(
    user: str = typer.Option(..., help="Unique device name"),
    server: str = typer.Option("http://127.0.0.1:8000", help="Relay URL"),
    peer: str | None = typer.Option(None, help="Initial conversation peer"),
    prekeys: int = typer.Option(DEFAULT_PREKEY_COUNT, min=0, max=1000, help="One-time prekeys"),
) -> None:
    """Register a device and exchange encrypted messages until exit."""
    try:
        asyncio.run(run_chat(user, server, peer, prekeys))
    except (RelayClientError, ProtocolError, ValidationError) as exc:
        typer.echo(f"Client failed: {exc}", err=True)
        raise typer.Exit(1) from exc
