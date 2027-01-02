"""Client startup and command dispatch."""

import tomllib

import typer
from nso_protocol.encryption import EncryptionMode
from pydantic import ValidationError
from pydantic_settings import SettingsError

from nso_client.chat import COMMANDS, dispatch, report_error
from nso_client.startup.cli import app as app
from nso_client.startup.config import VERSION, load_runtime_config
from nso_client.startup.env import client_directory
from nso_client.startup.identity import seed_profiles
from nso_client.startup.messaging import open_messaging


@app.command()
def version(ctx: typer.Context) -> None:
    """Show the client version."""
    ctx.obj = load_runtime_config(profile=ctx.obj)
    typer.echo(VERSION)


@app.command()
def chat(ctx: typer.Context) -> None:
    """Start an interactive messaging session."""
    runtime = load_runtime_config(profile=ctx.obj)
    with open_messaging(runtime) as result:
        if result.is_err:
            report_error(result.unwrap_err())
            raise typer.Exit(code=2)
        service = result.unwrap()
        if runtime.settings.encryption_mode == EncryptionMode.ENCRYPTED:
            typer.echo("ENCRYPTED chat. Peer identities are unverified on first contact.")
        else:
            typer.echo("PLAIN local chat. Synthetic data only. Senders are unverified.")
        typer.echo(COMMANDS)
        while True:
            try:
                line = input("nso> ")
            except (EOFError, KeyboardInterrupt):
                typer.echo()
                return
            try:
                if not dispatch(service, line):
                    return
            except UnicodeEncodeError:
                typer.echo("Use valid UTF-8 text.", err=True)
            except KeyboardInterrupt:
                typer.echo("Interrupted. The relay operation may have completed.", err=True)
                return


@app.command()
def init_identity(ctx: typer.Context, users: list[str]) -> None:
    """Create separate local identities for one or more users."""
    settings = load_runtime_config(profile=ctx.obj).settings
    try:
        result = seed_profiles(
            client_directory() / ".env.profiles",
            users,
            settings.environment,
            settings.prekey_batch_size,
        )
    except OSError:
        typer.echo("Could not create local identity files.", err=True)
        raise typer.Exit(code=2) from None
    if result.is_err:
        typer.echo(result.unwrap_err().value, err=True)
        raise typer.Exit(code=2)
    for path in result.unwrap():
        typer.echo(f"Created {path}/.env")


def main() -> None:
    try:
        app()
    except ValidationError as exc:
        errors = [
            f"{error['loc'][0] if error['loc'] else 'profile'}: {error['msg']}"
            for error in exc.errors(include_input=False)
        ]
        typer.echo(
            "Check NSO_CLIENT_ENV, NSO_CLIENT_PREKEY_BATCH_SIZE and the client profile\n"
            + "\n".join(errors),
            err=True,
        )
        raise SystemExit(2) from None
    except (OSError, UnicodeError, tomllib.TOMLDecodeError, SettingsError):
        typer.echo("Could not read client configuration", err=True)
        raise SystemExit(2) from None
