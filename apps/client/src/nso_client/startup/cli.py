"""Parse the client profile before dispatching a command."""

from typing import Annotated, Optional

import typer

from nso_client.startup.config import VERSION
from nso_client.startup.env import Profile

app = typer.Typer(
    add_completion=False,
    context_settings={"help_option_names": ["-h", "--help"]},
)


@app.callback(invoke_without_command=True)
def cli(
    ctx: typer.Context,
    profile: Annotated[
        Optional[Profile],
        typer.Option("--env", help="Select a profile. Uses NSO_CLIENT_ENV, then prod."),
    ] = None,
    show_version: Annotated[
        bool, typer.Option("--version", help="Show the client version.")
    ] = False,
) -> None:
    if ctx.invoked_subcommand is None:
        typer.echo(VERSION if show_version else ctx.get_help())
        return
    ctx.obj = profile
