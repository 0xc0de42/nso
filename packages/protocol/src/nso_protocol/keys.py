"""Client-side generation of public device keys."""

from enum import StrEnum
from typing import Protocol

from nso_contracts.requests import PublicKeyBundle
from option import Result


class BundleGenerationError(StrEnum):
    UNAVAILABLE = "unavailable"


class KeyBundleGenerator(Protocol):
    def generate(self) -> Result[PublicKeyBundle, BundleGenerationError]:
        """Return only publishable material. The caller owns device registration."""
        ...
