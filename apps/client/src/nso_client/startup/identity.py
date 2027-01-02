"""Provision local identity directories without replacing existing credentials."""

import os
import stat
from collections.abc import Sequence
from contextlib import ExitStack
from enum import StrEnum
from pathlib import Path

from nso_contracts.shared import is_valid_user_id
from nso_protocol.encrypted.identity import generate_identity
from option import Err, Ok, Result

from nso_client.startup.env import Profile


class SeedError(StrEnum):
    INVALID_USERS = "Provide distinct user IDs containing only letters, digits, _ or -."
    UNSAFE_ROOT = "Identity storage must be a private directory owned by the current user."
    EXISTS = "A requested identity already exists. No profiles were replaced."


def _write_private(path: Path, data: bytes, cleanup: ExitStack) -> None:
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode=0o600)
    with os.fdopen(descriptor, "wb") as stream:
        cleanup.callback(path.unlink)
        stream.write(data)


def seed_profiles(
    root: Path, users: Sequence[str], profile: Profile, batch_size: int
) -> Result[tuple[Path, ...], SeedError]:
    """Publish the .env last and roll back only files created in this call."""
    if not users or len(set(users)) != len(users) or not all(map(is_valid_user_id, users)):
        return Err(SeedError.INVALID_USERS)
    root.mkdir(mode=0o700, exist_ok=True)
    info = root.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        return Err(SeedError.UNSAFE_ROOT)
    directories = tuple(root / user for user in users)
    if any(path.exists() or path.is_symlink() for path in directories):
        return Err(SeedError.EXISTS)

    with ExitStack() as cleanup:
        for directory in directories:
            directory.mkdir(mode=0o700)
            cleanup.callback(directory.rmdir)
            keys = generate_identity()
            _write_private(directory / "identity.key", keys.agreement, cleanup)
            _write_private(directory / "signing.key", keys.signing, cleanup)
            settings = (
                f"NSO_CLIENT_ENV={profile}\n"
                f"NSO_CLIENT_PREKEY_BATCH_SIZE={batch_size}\n"
                f"NSO_CLIENT_IDENTITY__USER_ID={directory.name}\n"
                "NSO_CLIENT_IDENTITY__AGREEMENT_KEY=identity.key\n"
                "NSO_CLIENT_IDENTITY__SIGNING_KEY=signing.key\n"
            )
            _write_private(directory / ".env", settings.encode(), cleanup)
        cleanup.pop_all()
    return Ok(directories)
