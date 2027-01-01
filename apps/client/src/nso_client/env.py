"""Client process settings."""

from pathlib import Path
from typing import Literal, Self

from option import Err, Ok, Result
from pydantic import AnyHttpUrl, Field, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict, SettingsError


class ClientSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="NSO_CLIENT_",
        env_file_encoding="utf-8",
        frozen=True,
        extra="ignore",
    )

    server_url: AnyHttpUrl
    timeout_seconds: float = Field(gt=0, allow_inf_nan=False)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
    prekey_batch_size: int = Field(gt=0)

    @classmethod
    def load(cls) -> Result[Self, tuple[str, ...]]:
        """Return validated settings or all configuration errors without input values."""
        directory = Path("apps/client")
        try:
            path = directory / ".env" if directory.is_dir() else Path(".env")
            return Ok(cls(_env_file=path))
        except ValidationError as exc:
            errors = []
            for error in exc.errors(include_input=False):
                name = f"NSO_CLIENT_{error['loc'][0]}".upper()
                reason = "required" if error["type"] == "missing" else error["msg"]
                errors.append(f"{name}: {reason}")
            return Err(tuple(errors))
        except (OSError, UnicodeError, SettingsError):
            return Err(("Could not read client configuration",))
