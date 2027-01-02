"""Predefined client profiles and selection."""

import tomllib
from dataclasses import dataclass, field
from importlib.metadata import version
from pathlib import Path
from typing import Final, Literal, Optional, Self

from nso_contracts.requests import ResponseLimit
from nso_logging import (
    ApplicationLogger,
    MessageLogger,
    configure_logger,
    get_logger,
    silence_http_diagnostics,
)
from nso_protocol.encryption import EncryptionMode
from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, model_validator

from nso_client.startup.env import IdentityProfile, Profile, load_environment

VERSION: Final = version("nso-client")


class ProfileSettings(BaseModel):
    """Nonsecret settings supplied exclusively by a TOML profile."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    server_url: AnyHttpUrl
    timeout_seconds: float = Field(gt=0, allow_inf_nan=False)
    max_response_bytes: ResponseLimit
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
    encryption_mode: EncryptionMode

    @model_validator(mode="after")
    def validate_relay_url(self) -> Self:
        url = self.server_url
        if url.query is not None or url.fragment is not None or url.username or url.password:
            raise ValueError("Relay URL cannot contain credentials, query or fragment")
        return self


class ClientSettings(ProfileSettings):
    """Complete immutable configuration after merging validated sources."""

    environment: Profile
    prekey_batch_size: int = Field(gt=0)
    identity: Optional[IdentityProfile] = Field(repr=False, exclude=True)

    @model_validator(mode="after")
    def require_encryption(self) -> Self:
        if self.environment == Profile.PROD and self.encryption_mode != EncryptionMode.ENCRYPTED:
            raise ValueError("prod requires encryption_mode=ENCRYPTED")
        return self


_PACKAGE = Path(__file__).resolve().parents[1]
PROFILE_DIR = _PACKAGE.parent.parent if _PACKAGE.parent.name == "src" else _PACKAGE
PROFILE_FILES: Final = {Profile.DEV: "dev.toml", Profile.PROD: "prod.toml"}


def load_config(profile: Optional[Profile] = None) -> ClientSettings:
    environment = load_environment(profile)
    selected = environment.env
    with (PROFILE_DIR / PROFILE_FILES[selected]).open("rb") as stream:
        values = tomllib.load(stream)
    settings = ProfileSettings.model_validate(values)
    return ClientSettings.model_validate(
        {
            **settings.model_dump(),
            "environment": selected,
            "prekey_batch_size": environment.prekey_batch_size,
            "identity": environment.identity,
        }
    )


@dataclass(frozen=True, slots=True)
class RuntimeConfig:
    """Validated settings and the process-owned, mutable application logger."""

    settings: ClientSettings
    logger: ApplicationLogger = field(repr=False, compare=False)
    messages: MessageLogger = field(repr=False, compare=False)


_LOGGER = get_logger("nso.client")


def load_runtime_config(profile: Optional[Profile] = None) -> RuntimeConfig:
    """Validate configuration before initializing the shared application logger.

    Startup owns logging configuration. Repeated calls reuse the handler and
    apply the latest validated level to the same process-wide logger.
    """
    settings = load_config(profile)
    logger = configure_logger(_LOGGER, settings.log_level)
    silence_http_diagnostics()
    messages = MessageLogger(
        logger=logger, include_content=settings.encryption_mode == EncryptionMode.PLAIN
    )
    return RuntimeConfig(settings=settings, logger=logger, messages=messages)
