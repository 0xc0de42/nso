"""Resolve the client profile and required environment settings."""

from enum import StrEnum
from pathlib import Path
from typing import Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Profile(StrEnum):
    DEV = "dev"
    PROD = "prod"


class Environment(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="NSO_CLIENT_",
        env_file_encoding="utf-8",
        frozen=True,
        extra="forbid",
    )

    env: Profile = Profile.PROD
    prekey_batch_size: int = Field(gt=0)


def load_environment(profile: Optional[Profile] = None) -> Environment:
    directory = Path("apps/client")
    path = directory / ".env" if directory.is_dir() else Path(".env")
    if profile is not None:
        return Environment(env=profile, _env_file=path)
    return Environment(_env_file=path)
