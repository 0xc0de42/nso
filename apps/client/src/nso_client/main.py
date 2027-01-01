"""Client startup and command dispatch."""

import logging
import tomllib

import typer
from pydantic import ValidationError
from pydantic_settings import SettingsError

from nso_client.startup.cli import app
from nso_client.startup.config import VERSION, load_config


@app.command()
def version(ctx: typer.Context) -> None:
    """Show the client version."""
    settings = load_config(profile=ctx.obj)
    logging.basicConfig(level=settings.log_level)
    typer.echo(VERSION)


def main() -> None:
    try:
        app()
    except ValidationError as exc:
        errors = [
            f"{error['loc'][0] if error['loc'] else 'profile'}: {error['msg']}"
            for error in exc.errors(include_input=False)
        ]
        typer.echo("Check NSO_CLIENT_ENV and the client profile\n" + "\n".join(errors), err=True)
        raise SystemExit(2) from None
    except (OSError, UnicodeError, tomllib.TOMLDecodeError, SettingsError):
        typer.echo("Could not read client configuration", err=True)
        raise SystemExit(2) from None
