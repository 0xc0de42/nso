"""Select messaging dependencies before opening a client-owned connection pool."""

from collections.abc import Iterator
from contextlib import contextmanager

from nso_protocol.encryption import EncryptionError, EncryptionMode
from nso_protocol.plain import PlainEncryption, PlainKeyBundleGenerator
from option import Err, Ok, Result

from nso_client.messaging import MessagingError, MessagingService
from nso_client.relay_api import open_relay_api
from nso_client.startup.config import RuntimeConfig
from nso_client.startup.env import Profile


@contextmanager
def open_messaging(
    runtime: RuntimeConfig,
) -> Iterator[Result[MessagingService, MessagingError | EncryptionError]]:
    """Allow only synthetic local integration runs until encrypted sessions exist."""
    settings = runtime.settings
    if settings.environment != Profile.DEV or settings.encryption_mode != EncryptionMode.PLAIN:
        yield Err(EncryptionError.UNAVAILABLE)
        return
    if settings.server_url.host not in {"127.0.0.1", "[::1]", "localhost"}:
        yield Err(MessagingError.LOCAL_RELAY_REQUIRED)
        return
    keys = PlainKeyBundleGenerator(settings.prekey_batch_size)
    with open_relay_api(settings) as relay:
        yield Ok(MessagingService(relay, keys, PlainEncryption(), runtime.messages))
