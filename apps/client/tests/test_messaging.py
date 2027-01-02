"""Identity validation and ownership of the encrypted client's relay connection."""

import logging
import os
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
from nso_client.startup.config import RuntimeConfig, load_config
from nso_client.startup.env import Profile
from nso_client.startup.identity import seed_profiles
from nso_client.startup.messaging import open_messaging
from nso_contracts.responses import DeviceRegistered
from nso_logging import MessageLogger
from nso_protocol.encryption import EncryptionError
from option import Ok


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in tuple(os.environ):
        if key.startswith("NSO_CLIENT_"):
            monkeypatch.delenv(key)


@pytest.mark.parametrize("profile", [Profile.DEV, Profile.PROD])
def test_identity_required_before_opening_http(
    profile: Profile, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("NSO_CLIENT_PREKEY_BATCH_SIZE", "2")
    logger = logging.Logger("test")
    runtime = RuntimeConfig(load_config(profile), logger, MessageLogger(logger))
    with patch("nso_client.startup.messaging.open_relay_api") as open_api:
        with open_messaging(runtime) as result:
            assert result.unwrap_err() is EncryptionError.INVALID_IDENTITY
        open_api.assert_not_called()


def test_factory_registers_configured_limits_and_closes_pool(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (alice,) = seed_profiles(tmp_path, ["alice"], Profile.DEV, 2).unwrap()
    monkeypatch.chdir(alice)
    logger = logging.Logger("test")
    settings = load_config()
    runtime = RuntimeConfig(settings, logger, MessageLogger(logger))
    with patch("nso_client.startup.messaging.open_relay_api") as open_api:
        pool = open_api.return_value
        relay = pool.__enter__.return_value
        relay.register_device.return_value = Ok(
            DeviceRegistered(status="registered", device_id=uuid4())
        )
        with open_messaging(runtime) as result:
            result.unwrap().register("alice").unwrap()
            open_api.assert_called_once_with(settings)
            request = relay.register_device.call_args.args[0]
            assert request.user_id == "alice"
            assert len(request.one_time_pre_keys) == 2
            assert request.max_response_bytes == settings.max_response_bytes
            pool.__exit__.assert_not_called()
        pool.__exit__.assert_called_once()
