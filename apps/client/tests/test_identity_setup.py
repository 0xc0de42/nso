"""Local configuration and failure handling for seed profiles."""

import os
from pathlib import Path
from unittest.mock import patch

import pytest
from nso_client.startup.config import load_config
from nso_client.startup.env import Profile
from nso_client.startup.identity import SeedError, seed_profiles
from pydantic import ValidationError


def test_failed_write_rolls_back_new_profiles(tmp_path: Path) -> None:
    original = os.open

    def fail_second(path: Path, flags: int, mode: int) -> int:
        if path.parent.name == "bob" and path.name == "signing.key":
            raise OSError("failed")
        return original(path, flags, mode)

    with (
        patch("nso_client.startup.identity.os.open", side_effect=fail_second),
        pytest.raises(OSError),
    ):
        seed_profiles(tmp_path, ["alice", "bob"], Profile.PROD, 3)
    assert not list(tmp_path.iterdir())


def test_rejects_shared_storage(tmp_path: Path) -> None:
    root = tmp_path / "identities"
    root.mkdir()
    root.chmod(0o755)
    assert seed_profiles(root, ["eve"], Profile.PROD, 1).unwrap_err() is SeedError.UNSAFE_ROOT
    assert not list(root.iterdir())


def test_identity_files_are_validated_together(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in os.environ.copy():
        if name.startswith("NSO_CLIENT_"):
            monkeypatch.delenv(name)
    (alice,) = seed_profiles(tmp_path, ["alice"], Profile.PROD, 2).unwrap()
    monkeypatch.chdir(alice)
    settings = load_config()
    assert settings.environment == Profile.PROD
    assert settings.identity is not None
    assert settings.identity.user_id == "alice"
    assert settings.identity.agreement_key.samefile(alice / "identity.key")
    assert settings.identity.signing_key.samefile(alice / "signing.key")
    assert "identity" not in settings.model_dump()
    assert "identity.key" not in repr(settings)

    monkeypatch.setenv("NSO_CLIENT_IDENTITY__SIGNING_KEY", "identity.key")
    with pytest.raises(ValidationError, match="separate files"):
        load_config()
