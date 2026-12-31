"""Architectural smoke checks; real message round trips are not implemented yet."""

import tomllib
from pathlib import Path


def test_server_has_no_protocol_dependency() -> None:
    root = Path(__file__).resolve().parents[2]
    project = tomllib.loads((root / "apps/server/pyproject.toml").read_text())
    assert "nso-protocol" not in project["project"]["dependencies"]
