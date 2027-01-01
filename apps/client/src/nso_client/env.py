"""Select the client profile from the process environment or a local file."""

from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="NSO_CLIENT_",
        env_file_encoding="utf-8",
        frozen=True,
        extra="forbid",
    )

    env: Literal["dev", "prod"]


def load_environment() -> Environment:
    directory = Path("apps/client")
    return Environment(_env_file=directory / ".env" if directory.is_dir() else Path(".env"))
