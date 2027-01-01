"""Parse client options before dispatching a command."""

from typing import Annotated, Optional

import typer

from nso_client.config import ClientOptions

app = typer.Typer(
    help="NSO educational encrypted messaging client.",
    epilog="Select a profile with NSO_CLIENT_ENV=dev or prod.",
    context_settings={"help_option_names": ["-h", "--help"]},
)


@app.callback()
def cli(
    ctx: typer.Context,
    server_url: Annotated[Optional[str], typer.Option(help="Relay HTTP or HTTPS URL.")] = None,
    timeout_seconds: Annotated[
        Optional[float], typer.Option(help="Request timeout in seconds.")
    ] = None,
    log_level: Annotated[Optional[str], typer.Option(help="Client logging level.")] = None,
    prekey_batch_size: Annotated[
        Optional[int], typer.Option(help="Number of one-time pre-keys per batch.")
    ] = None,
) -> None:
    """Override settings from the selected client profile."""
    ctx.obj = ClientOptions(
        server_url=server_url,
        timeout_seconds=timeout_seconds,
        log_level=log_level,
        prekey_batch_size=prekey_batch_size,
    )
