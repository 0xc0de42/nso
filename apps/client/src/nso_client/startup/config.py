"""Resolve the client profile and explicit CLI options."""

import tomllib
from pathlib import Path
from typing import Literal, Optional, Self, TypedDict, Unpack

from nso_protocol.protection import EncryptionMode
from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, model_validator

from nso_client.startup.env import load_environment

# Source checkouts keep profiles beside pyproject.toml. Wheels bundle them in the package.
_PACKAGE = Path(__file__).resolve().parents[1]
PROFILES = _PACKAGE.parent.parent if _PACKAGE.parent.name == "src" else _PACKAGE


class ClientOptions(TypedDict, total=False):
    server_url: Optional[str]
    timeout_seconds: Optional[float]
    log_level: Optional[str]
    prekey_batch_size: Optional[int]


class ClientSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    environment: Literal["dev", "prod"]
    server_url: AnyHttpUrl
    timeout_seconds: float = Field(gt=0, allow_inf_nan=False)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
    prekey_batch_size: int = Field(gt=0)
    encryption_mode: EncryptionMode

    @model_validator(mode="after")
    def require_encryption(self) -> Self:
        if self.environment == "prod" and self.encryption_mode != EncryptionMode.ENCRYPTED:
            raise ValueError("prod requires encryption_mode=ENCRYPTED")
        return self


def load_config(**overrides: Unpack[ClientOptions]) -> ClientSettings:
    environment = load_environment().env
    with (PROFILES / f"{environment}.toml").open("rb") as stream:
        values = tomllib.load(stream)
    values.update({key: value for key, value in overrides.items() if value is not None})
    return ClientSettings.model_validate({**values, "environment": environment})
