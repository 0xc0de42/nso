"""Predefined server profiles and selection."""

import argparse
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass, field
from importlib.metadata import version
from pathlib import Path
from typing import Final, Literal, Optional

from nso_logging import ApplicationLogger, configure_logger, get_logger
from pydantic import BaseModel, ConfigDict, Field, field_validator
from validators import hostname

from nso_server.startup.env import Profile, load_environment

VERSION: Final = version("nso-server")


class ServerSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    environment: Profile
    host: str = Field(min_length=1, max_length=253)
    max_mailbox_size: int = Field(gt=0, strict=True)
    port: int = Field(ge=1, le=65535)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

    @field_validator("host")
    @classmethod
    def validate_host(cls, host: str) -> str:
        if host.removesuffix(".").isdigit() or not hostname(
            host, may_have_port=False, rfc_1034=True
        ):
            raise ValueError("Expected an IP address or hostname")
        return host


_PACKAGE = Path(__file__).resolve().parents[1]
PROFILE_DIR = _PACKAGE.parent.parent if _PACKAGE.parent.name == "src" else _PACKAGE
PROFILE_FILES: Final = {Profile.DEV: "dev.toml", Profile.PROD: "prod.toml"}


def load_config(argv: Optional[Sequence[str]] = None) -> ServerSettings:
    parser = argparse.ArgumentParser(
        description="Start the NSO development relay.",
        allow_abbrev=False,
    )
    parser.add_argument(
        "--env",
        type=Profile,
        choices=list(Profile),
        help="Select a profile. Required if NSO_SERVER_ENV is unset.",
    )
    parser.add_argument(
        "--version", action="version", version=VERSION, help="Show the server version."
    )
    selected = load_environment(parser.parse_args(argv).env).env
    with (PROFILE_DIR / PROFILE_FILES[selected]).open("rb") as stream:
        values = tomllib.load(stream)
    return ServerSettings.model_validate({**values, "environment": selected})


@dataclass(frozen=True, slots=True)
class RuntimeConfig:
    """Validated settings and the process-owned, mutable application logger."""

    settings: ServerSettings
    logger: ApplicationLogger = field(repr=False, compare=False)


_LOGGER = get_logger("nso.server")


def load_runtime_config(argv: Optional[Sequence[str]] = None) -> RuntimeConfig:
    """Validate configuration before initializing the shared application logger.

    Startup owns logging configuration. Repeated calls reuse the handler and
    apply the latest validated level to the same process-wide logger.
    """
    settings = load_config(argv)
    logger = configure_logger(_LOGGER, settings.log_level)
    return RuntimeConfig(settings=settings, logger=logger)
