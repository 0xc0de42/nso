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
@pytest.mark.parametrize("args", [[], ["version"], ["chat"]])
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


def test_chat_rejects_encrypted_mode_before_prompt(tmp_path: Path) -> None:
    result = run_client(tmp_path, "--env", "prod", "chat", batch_size="1")
    assert result.returncode == 2
    assert "Encrypted chat is unavailable" in result.stderr
    assert "nso>" not in result.stdout


def test_chat_requires_configuration(tmp_path: Path) -> None:
    result = run_client(tmp_path, "--env", "dev", "chat")
    assert result.returncode == 2
    assert "prekey_batch_size" in result.stderr
