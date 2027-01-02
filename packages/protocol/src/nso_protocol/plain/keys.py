"""Synthetic public fields with no corresponding private keys or valid signatures."""

from dataclasses import dataclass
from secrets import token_bytes

from nso_contracts.requests import PublicKeyBundle
from nso_contracts.shared import PublicPreKey, SignedPreKey
from option import Ok, Result

from nso_protocol.keys import BundleGenerationError


@dataclass(frozen=True, slots=True)
class PlainKeyBundleGenerator:
    batch_size: int

    def __post_init__(self) -> None:
        if type(self.batch_size) is not int or self.batch_size < 1:
            raise ValueError("Batch size must be a positive integer")

    def generate(self) -> Result[PublicKeyBundle, BundleGenerationError]:
        """Allocate fresh placeholders with IDs scoped to this device bundle."""
        bundle = PublicKeyBundle(
            identity_key=token_bytes(32),
            signing_key=token_bytes(32),
            signed_pre_key=SignedPreKey(
                key_id=1, public_key=token_bytes(32), signature=token_bytes(64)
            ),
            one_time_pre_keys=tuple(
                PublicPreKey(key_id=key_id, public_key=token_bytes(32))
                for key_id in range(2, self.batch_size + 2)
            ),
        )
        return Ok(bundle)
