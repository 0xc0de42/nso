"""Command-line entry point; messaging commands will be added with the protocol."""

import typer

app = typer.Typer(help="NSO educational encrypted messaging client.")


@app.callback()
def cli() -> None:
    """NSO client."""


@app.command()
def version() -> None:
    """Show the client version."""
    typer.echo("0.1.0")
