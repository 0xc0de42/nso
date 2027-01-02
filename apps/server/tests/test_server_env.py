import json
import logging
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import pytest
from flask import Flask
from nso_server.main import main
from nso_server.startup import config


@pytest.fixture(autouse=True)
def isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("NSO_SERVER_ENV", raising=False)
    logger = logging.Logger("nso.server")
    monkeypatch.setattr(config, "_LOGGER", logger)
    yield
    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()


def test_missing_selector_defaults_to_prod(capsys: pytest.CaptureFixture[str]) -> None:
    with patch.object(Flask, "run") as run:
        main([])
    run.assert_called_once_with(host="127.0.0.1", port=8000, debug=False, load_dotenv=False)
    assert "env=prod " in json.loads(capsys.readouterr().err)["message"]


@pytest.mark.parametrize("value", ["", "staging"])
def test_invalid_process_selector_does_not_default(
    value: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NSO_SERVER_ENV", value)
    with patch.object(Flask, "run") as run, pytest.raises(SystemExit):
        main([])
    run.assert_not_called()


def test_workspace_server_only() -> None:
    directory = Path("apps/server")
    directory.mkdir(parents=True)
    sample = Path(__file__).resolve().parents[1] / ".env.example"
    (directory / ".env").write_bytes(sample.read_bytes())
    assert config.load_config([]).environment == "prod"
    (directory / ".env").write_text("NSO_SERVER_ENV=dev")
    assert config.load_config([]).environment == "dev"
    (directory / ".env").rename(".env")
    assert config.load_config([]).environment == "prod"


@pytest.mark.parametrize("flag", ["-h", "--help", "--unknown"])
def test_args_before_config(flag: str) -> None:
    with patch.object(Flask, "run") as run, pytest.raises(SystemExit) as exit_info:
        main([flag])
    assert exit_info.value.code == (2 if flag == "--unknown" else 0)
    assert config._LOGGER.handlers == []
    run.assert_not_called()


@pytest.mark.parametrize("data", [b"NSO_SERVER_ENV=../prod", b"\xff", b"NSO_SERVER_ENV="])
def test_bad_selector(data: bytes) -> None:
    Path(".env").write_bytes(data)
    with patch.object(Flask, "run") as run, pytest.raises(SystemExit):
        main([])
    run.assert_not_called()


@pytest.mark.parametrize("flag", ["--host", "--port", "--log-level", "--profile", "--en"])
def test_no_other_flags(flag: str) -> None:
    with patch.object(Flask, "run") as run, pytest.raises(SystemExit) as error:
        main([flag, "dev"])
    run.assert_not_called()
    assert error.value.code == 2


@pytest.mark.parametrize("profile", ["dev", "prod"])
def test_flag_alone_selects_profile(profile: str) -> None:
    with patch.object(Flask, "run") as run:
        main(["--env", profile])
    run.assert_called_once_with(host="127.0.0.1", port=8000, debug=False, load_dotenv=False)


def test_invalid_profile_flag() -> None:
    with patch.object(Flask, "run") as run, pytest.raises(SystemExit) as error:
        main(["--env", "staging"])
    assert error.value.code == 2
    run.assert_not_called()


def test_version_flag_without_configuration(capsys: pytest.CaptureFixture[str]) -> None:
    from importlib.metadata import version

    Path(".env").write_text("NSO_SERVER_ENV=invalid")
    with patch.object(Flask, "run") as run, pytest.raises(SystemExit) as error:
        main(["--version"])
    assert error.value.code == 0
    assert capsys.readouterr().out.strip() == version("nso-server")
    assert config._LOGGER.handlers == []
    run.assert_not_called()


@pytest.mark.parametrize(("profile", "level"), [("dev", "DEBUG"), ("prod", "INFO")])
def test_only_public_settings_printed(
    profile: str, level: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from nso_server.startup.config import VERSION

    monkeypatch.setenv("NSO_SERVER_SECRET", "private-marker")
    with patch.object(Flask, "run"):
        main(["--env", profile])
    output = capsys.readouterr()
    assert output.out == ""
    assert json.loads(output.err)["message"] == (
        f"nso-server {VERSION} | env={profile} host=127.0.0.1 port=8000 log_level={level} "
        "max_mailbox_size=1000"
    )
    assert "private-marker" not in output.err


@pytest.mark.parametrize("contents", ["", "[", "port=8000", "secret='private-marker'"])
def test_invalid_profile_does_not_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, contents: str
) -> None:
    from nso_server.startup import config

    (tmp_path / "prod.toml").write_text(contents)
    monkeypatch.setattr(config, "PROFILE_DIR", tmp_path)
    with patch.object(Flask, "run") as run, pytest.raises(SystemExit) as error:
        main(["--env", "prod"])
    run.assert_not_called()
    assert "private-marker" not in str(error.value)
