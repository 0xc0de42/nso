"""Command-line entry point; messaging commands will be added with the protocol."""

import logging

import typer

from nso_client.env import ClientSettings

app = typer.Typer(
    help="NSO educational encrypted messaging client.",
    context_settings={"help_option_names": ["-h", "--help"]},
)


@app.callback()
def cli() -> None:
    """NSO client."""


@app.command()
def version() -> None:
    """Show the client version."""
    result = ClientSettings.load()
    if result.is_err:
        message = "Configuration errors\n" + "\n".join(result.unwrap_err())
        typer.echo(message, err=True)
        raise typer.Exit(code=2)
    settings = result.unwrap()
    logging.basicConfig(level=settings.log_level)
    typer.echo("0.1.0")
