"""Predefined client profiles and selection."""

import tomllib
from importlib.metadata import version
from pathlib import Path
from typing import Final, Literal, Optional, Self

from nso_protocol.protection import EncryptionMode
from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, model_validator

from nso_client.startup.env import Profile, load_environment

VERSION: Final = version("nso-client")


class ClientSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    environment: Profile
    server_url: AnyHttpUrl
    timeout_seconds: float = Field(gt=0, allow_inf_nan=False)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
    prekey_batch_size: int = Field(gt=0)
    encryption_mode: EncryptionMode

    @model_validator(mode="after")
    def require_encryption(self) -> Self:
        if self.environment == Profile.PROD and self.encryption_mode != EncryptionMode.ENCRYPTED:
            raise ValueError("prod requires encryption_mode=ENCRYPTED")
        return self


_PACKAGE = Path(__file__).resolve().parents[1]
PROFILE_DIR = _PACKAGE.parent.parent if _PACKAGE.parent.name == "src" else _PACKAGE
PROFILE_FILES: Final = {Profile.DEV: "dev.toml", Profile.PROD: "prod.toml"}


def load_config(profile: Optional[Profile] = None) -> ClientSettings:
    selected = load_environment(profile).env
    with (PROFILE_DIR / PROFILE_FILES[selected]).open("rb") as stream:
        values = tomllib.load(stream)
    return ClientSettings.model_validate({**values, "environment": selected})
