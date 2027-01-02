"""Select messaging dependencies before opening a client-owned connection pool."""

from collections.abc import Iterator
from contextlib import contextmanager

from nso_protocol.encrypted.device import create_device
from nso_protocol.encrypted.identity import IdentityFiles
from nso_protocol.encryption import EncryptionError
from option import Err, Ok, Result

from nso_client.encrypted import EncryptedMessagingService
from nso_client.messaging import ChatService
from nso_client.relay_api import open_relay_api
from nso_client.startup.config import RuntimeConfig


@contextmanager
def open_messaging(
    runtime: RuntimeConfig,
) -> Iterator[Result[ChatService, EncryptionError]]:
    """Validate identity inputs before opening the relay."""
    settings = runtime.settings
    profile = settings.identity
    if profile is None:
        yield Err(EncryptionError.INVALID_IDENTITY)
        return
    files = IdentityFiles(profile.agreement_key.read_bytes(), profile.signing_key.read_bytes())
    device = create_device(files, settings.prekey_batch_size)
    if device.is_err:
        yield Err(device.unwrap_err())
        return
    with open_relay_api(settings) as relay:
        service = EncryptedMessagingService(
            relay, profile.user_id, device.unwrap(), runtime.messages, settings.max_response_bytes
        )
        # A suspended generator must not retain the original private pre-key pool.
        del files, device
        yield Ok(service)
