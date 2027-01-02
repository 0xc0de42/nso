"""Resolve the client profile and required environment settings."""

from enum import StrEnum
from pathlib import Path
from typing import Optional, Self

from nso_contracts.shared import UserId
from pydantic import BaseModel, ConfigDict, Field, FilePath, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Profile(StrEnum):
    DEV = "dev"
    PROD = "prod"


class IdentityProfile(BaseModel):
    """Paths are relative to the individual client working directory."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    user_id: UserId
    agreement_key: FilePath = Field(repr=False)
    signing_key: FilePath = Field(repr=False)

    @model_validator(mode="after")
    def distinct_files(self) -> Self:
        if self.agreement_key.samefile(self.signing_key):
            raise ValueError("Identity keys require separate files")
        return self


class Environment(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="NSO_CLIENT_",
        env_nested_delimiter="__",
        env_file_encoding="utf-8",
        frozen=True,
        extra="forbid",
    )

    env: Profile = Profile.PROD
    prekey_batch_size: int = Field(gt=0)
    identity: Optional[IdentityProfile] = Field(default=None, repr=False)


def client_directory() -> Path:
    directory = Path("apps/client")
    return directory if directory.is_dir() else Path(".")


def load_environment(profile: Optional[Profile] = None) -> Environment:
    path = client_directory() / ".env"
    if profile is not None:
        return Environment(env=profile, _env_file=path)
    return Environment(_env_file=path)
