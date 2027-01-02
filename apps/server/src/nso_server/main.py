"""Local Flask relay entry point."""

import tomllib
from collections.abc import Sequence
from typing import Optional

from flask import Flask, Response, request
from nso_logging import ApplicationLogger, RequestEvent, flask_logger, werkzeug_logging
from pydantic import ValidationError
from pydantic_settings import SettingsError

from nso_server.relay import Relay
from nso_server.repository import InMemoryRelayRepository, RelayRepository
from nso_server.routes import create_routes
from nso_server.startup.config import VERSION, load_runtime_config


def create_app(repository: RelayRepository, logger: ApplicationLogger) -> Flask:
    app = Flask(__name__)
    app.logger = flask_logger(logger)
    app.register_blueprint(create_routes(Relay(repository, logger)))

    @app.after_request
    def log_request(response: Response) -> Response:
        logger.info(RequestEvent(request.endpoint or "unmatched", response.status_code))
        return response

    return app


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
    repository = InMemoryRelayRepository(max_mailbox_size=settings.max_mailbox_size)
    app = create_app(repository, runtime.logger)
    runtime.logger.info(
        f"nso-server {VERSION} | env={settings.environment} host={settings.host} "
        f"port={settings.port} log_level={settings.log_level} "
        f"max_mailbox_size={settings.max_mailbox_size}",
    )
    with werkzeug_logging(runtime.logger):
        app.run(host=settings.host, port=settings.port, debug=False, load_dotenv=False)
