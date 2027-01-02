"""Dependency boundaries for independent clients and the relay."""

import tomllib
from pathlib import Path


def test_server_has_no_protocol_dependency() -> None:
    root = Path(__file__).resolve().parents[2]
    project = tomllib.loads((root / "apps/server/pyproject.toml").read_text())
    assert "nso-protocol" not in project["project"]["dependencies"]


def test_only_protocol_declares_cryptography() -> None:
    root = Path(__file__).resolve().parents[2]
    members = tomllib.loads((root / "pyproject.toml").read_text())["tool"]["uv"]["workspace"][
        "members"
    ]
    owners = []
    for member in members:
        project = tomllib.loads((root / member / "pyproject.toml").read_text())["project"]
        if any(dep.startswith("cryptography") for dep in project["dependencies"]):
            owners.append(project["name"])
    assert owners == ["nso-protocol"]
