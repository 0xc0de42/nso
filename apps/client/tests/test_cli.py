"""Exercise the installed client including Typer dispatch and startup."""

import os
import subprocess
from pathlib import Path

import pytest


def run_client(directory: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {key: value for key, value in os.environ.items() if not key.startswith("NSO_CLIENT_")}
    return subprocess.run(
        ["nso-client", *args], cwd=directory, env=env, text=True, capture_output=True
    )


@pytest.mark.parametrize("flag", ["-h", "--help"])
@pytest.mark.parametrize("args", [[], ["version"]])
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
    assert run_client(tmp_path, "version").returncode != 0


@pytest.mark.parametrize("data", [b"", b"NSO_CLIENT_ENV=../prod", b"\xff"])
def test_bad_selector(tmp_path: Path, data: bytes) -> None:
    (tmp_path / ".env").write_bytes(data)
    result = run_client(tmp_path, "version")
    assert result.returncode != 0
    assert "Traceback" not in result.stderr
    assert "0.1.0" not in result.stdout


def test_invalid_overrides_reported_together(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("NSO_CLIENT_ENV=prod")
    result = run_client(tmp_path, "--timeout-seconds", "0", "--log-level", "bad-level", "version")
    assert result.returncode != 0
    assert "timeout_seconds" in result.stderr and "log_level" in result.stderr
    assert "bad-level" not in result.stderr


def test_cli_cannot_override_encryption_mode(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("NSO_CLIENT_ENV=prod")
    result = run_client(tmp_path, "--encryption-mode", "PLAIN", "version")
    assert result.returncode != 0
    assert "0.1.0" not in result.stdout
