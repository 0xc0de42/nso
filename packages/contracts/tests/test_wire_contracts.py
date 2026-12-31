import pytest
from pydantic import ValidationError

from nso_contracts.models import Envelope, Registration


def test_wire_contract_rejects_secret_fields_and_duplicate_prekeys() -> None:
    key = "12" * 32
    registration = {
        "user": "alice",
        "identity": {"agreement": key, "signing": key},
        "signed_prekey": {"id": 1, "public": key, "signature": "34" * 64},
        "one_time_prekeys": [{"id": 1, "public": key}, {"id": 1, "public": key}],
    }
    with pytest.raises(ValidationError):
        Registration.model_validate(registration)
    with pytest.raises(ValidationError):
        Envelope.model_validate(
            {
                "context": {
                    "sender": "alice",
                    "recipient": "bob",
                    "ratchet": {"public": key, "previous_count": 0, "number": 0},
                },
                "ciphertext": "ab" * 16,
                "tag": "cd" * 32,
                "plaintext": "must never cross this boundary",
            }
        )
