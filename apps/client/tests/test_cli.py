"""Exercise the installed client including Typer dispatch and startup."""

import os
import subprocess
from pathlib import Path
from typing import Optional

import pytest
from rich.text import Text


def run_client(
    directory: Path, *args: str, batch_size: Optional[str] = None
) -> subprocess.CompletedProcess[str]:
    env = {key: value for key, value in os.environ.items() if not key.startswith("NSO_CLIENT_")}
    if batch_size is not None:
        env["NSO_CLIENT_PREKEY_BATCH_SIZE"] = batch_size
    return subprocess.run(
        ["nso-client", *args], cwd=directory, env=env, text=True, capture_output=True
    )


@pytest.mark.parametrize("flag", ["-h", "--help"])
@pytest.mark.parametrize("args", [[], ["version"], ["chat"], ["init-identity"]])
def test_help_without_config(tmp_path: Path, flag: str, args: list[str]) -> None:
    result = run_client(tmp_path, *args, flag)
    assert result.returncode == 0
    assert "Usage" in result.stdout


def test_workspace_client_only(tmp_path: Path) -> None:
    directory = tmp_path / "apps/client"
    directory.mkdir(parents=True)
    sample = Path(__file__).resolve().parents[1] / ".env.example"
    (directory / ".env").write_bytes(sample.read_bytes())
    result = run_client(tmp_path, "version")
    assert result.returncode == 0
    assert result.stdout.strip() == "0.1.0"
    (directory / ".env").rename(tmp_path / ".env")
    (tmp_path / ".env").write_text("NSO_CLIENT_ENV=invalid")
    assert run_client(tmp_path, "version").returncode != 0


@pytest.mark.parametrize("data", [b"NSO_CLIENT_ENV=", b"NSO_CLIENT_ENV=../prod", b"\xff"])
def test_bad_selector(tmp_path: Path, data: bytes) -> None:
    (tmp_path / ".env").write_bytes(data)
    result = run_client(tmp_path, "version")
    assert result.returncode != 0
    assert "Traceback" not in result.stderr
    assert "0.1.0" not in result.stdout


@pytest.mark.parametrize(
    "flag",
    [
        "--server-url",
        "--timeout-seconds",
        "--prekey-batch-size",
        "--log-level",
        "--encryption-mode",
        "--profile",
    ],
)
def test_no_setting_overrides(tmp_path: Path, flag: str) -> None:
    result = run_client(tmp_path, flag, "dev", "version")
    assert result.returncode != 0
    assert "0.1.0" not in result.stdout


def test_help_lists_only_environment_and_help(tmp_path: Path) -> None:
    result = run_client(tmp_path, "--help")
    output = Text.from_ansi(result.stdout).plain
    assert "--env" in output
    assert "--help" in output
    for flag in ("--install-completion", "--show-completion", "--profile", "--server-url"):
        assert flag not in output


@pytest.mark.parametrize("profile", ["dev", "prod"])
def test_profile_flag_overrides_file(tmp_path: Path, profile: str) -> None:
    (tmp_path / ".env").write_text("NSO_CLIENT_ENV=invalid")
    result = run_client(tmp_path, "--env", profile, "version", batch_size="1000")
    assert result.returncode == 0
    assert result.stdout.strip() == "0.1.0"


def test_invalid_flag_never_falls_back(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("NSO_CLIENT_ENV=prod")
    result = run_client(tmp_path, "--env", "staging", "version")
    assert result.returncode != 0
    assert "0.1.0" not in result.stdout


def test_version_flag_without_configuration(tmp_path: Path) -> None:
    from importlib.metadata import version

    (tmp_path / ".env").write_text("NSO_CLIENT_ENV=invalid")
    result = run_client(tmp_path, "--version")
    assert result.returncode == 0
    assert result.stdout.strip() == version("nso-client")


@pytest.mark.parametrize("batch_size", [None, "", "0", "-1", "1.5", "private-marker"])
def test_missing_or_invalid_batch_exits_cleanly(tmp_path: Path, batch_size: Optional[str]) -> None:
    result = run_client(tmp_path, "version", batch_size=batch_size)
    assert result.returncode == 2
    assert "prekey_batch_size" in result.stderr
    assert "Traceback" not in result.stderr
    assert "private-marker" not in result.stderr
    assert result.stdout == ""


@pytest.mark.parametrize("flag", ["--help", "-h", "--version"])
def test_flags_ignore_invalid_batch(tmp_path: Path, flag: str) -> None:
    assert run_client(tmp_path, flag, batch_size="invalid").returncode == 0


def test_batch_from_process_environment(tmp_path: Path) -> None:
    result = run_client(tmp_path, "version", batch_size="23")
    assert result.returncode == 0
    assert result.stdout.strip() == "0.1.0"


@pytest.mark.parametrize("profile", ["dev", "prod"])
def test_encrypted_chat_requires_an_identity_before_prompt(tmp_path: Path, profile: str) -> None:
    result = run_client(tmp_path, "--env", profile, "chat", batch_size="1")
    assert result.returncode == 2
    assert "init-identity" in result.stderr
    assert "nso>" not in result.stdout


def test_chat_requires_configuration(tmp_path: Path) -> None:
    result = run_client(tmp_path, "--env", "dev", "chat")
    assert result.returncode == 2
    assert "prekey_batch_size" in result.stderr


def test_seed_five_independent_profiles(tmp_path: Path) -> None:
    users = ("alice", "bob", "carol", "dave", "eve")
    client = tmp_path / "apps/client"
    client.mkdir(parents=True)
    initial = "NSO_CLIENT_ENV=dev\nNSO_CLIENT_PREKEY_BATCH_SIZE=17\n"
    (client / ".env").write_text(initial)
    result = run_client(tmp_path, "--env", "prod", "init-identity", *users)
    assert result.returncode == 0, result.stderr
    assert "PRIVATE KEY" not in result.stdout + result.stderr
    assert (client / ".env").read_text() == initial
    root = client / ".env.profiles"
    assert root.stat().st_mode & 0o777 == 0o700
    keys = set()
    for user in users:
        directory = root / user
        assert directory.stat().st_mode & 0o777 == 0o700
        assert {p.name for p in directory.iterdir()} == {".env", "identity.key", "signing.key"}
        for path in directory.iterdir():
            assert path.stat().st_mode & 0o777 == 0o600
        data = (directory / ".env").read_text()
        assert "PRIVATE KEY" not in data
        assert f"NSO_CLIENT_IDENTITY__USER_ID={user}\n" in data
        assert "NSO_CLIENT_ENV=prod\n" in data
        assert "NSO_CLIENT_PREKEY_BATCH_SIZE=17\n" in data
        for key in directory.glob("*.key"):
            keys.add(key.read_bytes())
    assert len(keys) == 10
    assert run_client(root / "alice", "version").returncode == 0
    (root / "alice/identity.key").unlink()
    assert run_client(root / "alice", "version").returncode == 2


@pytest.mark.parametrize("users", [("bob", "../escape"), ("bob", "bob"), ("",), ()])
def test_seed_rejects_bad_names_before_writing(tmp_path: Path, users: tuple[str, ...]) -> None:
    result = run_client(tmp_path, "init-identity", *users, batch_size="3")
    assert result.returncode == 2
    assert not list(tmp_path.iterdir())


def test_seed_preserves_partial_or_existing_identities(tmp_path: Path) -> None:
    root = tmp_path / ".env.profiles"
    root.mkdir(mode=0o700)
    alice = root / "alice"
    alice.mkdir()
    (alice / "identity.key").write_bytes(b"private-marker")
    result = run_client(tmp_path, "init-identity", "bob", "alice", batch_size="4")
    assert result.returncode == 2
    assert "private-marker" not in result.stderr + result.stdout
    assert (alice / "identity.key").read_bytes() == b"private-marker"
    assert not (root / "bob").exists()
    assert not (alice / ".env").exists()


def test_seed_rejects_symlink_root(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.mkdir(mode=0o700)
    (tmp_path / ".env.profiles").symlink_to(target)
    result = run_client(tmp_path, "init-identity", "alice", batch_size="4")
    assert result.returncode == 2
    assert not list(target.iterdir())


def test_encrypted_startup_rejects_corrupt_identity(tmp_path: Path) -> None:
    result = run_client(tmp_path, "init-identity", "alice", batch_size="1")
    assert result.returncode == 0
    directory = tmp_path / ".env.profiles/alice"
    (directory / "identity.key").write_bytes(b"private-marker")
    result = run_client(directory, "chat")
    assert result.returncode == 2
    assert "private-marker" not in result.stderr + result.stdout
    assert "nso>" not in result.stdout
