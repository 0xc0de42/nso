"""Local Flask relay entry point."""

import tomllib
from collections.abc import Sequence
from typing import Optional

from flask import Flask
from pydantic import ValidationError
from pydantic_settings import SettingsError

from nso_server.routes import routes
from nso_server.startup.config import VERSION, load_runtime_config

app = Flask(__name__)
app.register_blueprint(routes)


def main(argv: Optional[Sequence[str]] = None) -> None:
    """Run the development relay with validated settings."""
    try:
        runtime = load_runtime_config(argv)
    except ValidationError as exc:
        errors = [f"{error['loc'][0]}: {error['msg']}" for error in exc.errors(include_input=False)]
        raise SystemExit(
            "Check NSO_SERVER_ENV and the server profile\n" + "\n".join(errors)
        ) from None
    except (OSError, UnicodeError, tomllib.TOMLDecodeError, SettingsError):
        raise SystemExit("Could not read server configuration") from None
    settings = runtime.settings
    runtime.logger.info(
        f"nso-server {VERSION} | env={settings.environment} host={settings.host} "
        f"port={settings.port} log_level={settings.log_level}",
    )
    app.run(host=settings.host, port=settings.port, debug=False, load_dotenv=False)
