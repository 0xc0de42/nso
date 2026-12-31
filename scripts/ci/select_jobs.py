"""Select affected component jobs from a complete pull-request diff."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path


def run_all() -> dict[str, bool]:
    return {name: True for name in ("protocol", "client", "server", "integration")}


def select(paths: list[str]) -> dict[str, bool]:
    """A shared change validates all consumers; unknown paths fail safe."""
    selected = {name: False for name in run_all()}
    for path in paths:
        if path.startswith("docs/") or path in {"README.md", "LICENSE"}:
            continue
        if path.startswith("apps/client/"):
            selected.update(client=True, integration=True)
        elif path.startswith("apps/server/"):
            selected.update(server=True, integration=True)
        elif path.startswith("packages/protocol/"):
            selected.update(protocol=True, client=True, integration=True)
        elif path.startswith("tests/e2e/"):
            selected["integration"] = True
        else:
            return run_all()
    return selected


def main() -> None:
    """PR checkouts are synthetic merge commits; compare against their base."""
    if os.environ.get("GITHUB_EVENT_NAME") == "pull_request":
        try:
            paths = subprocess.check_output(
                ["git", "diff", "--name-only", "HEAD^1", "HEAD"],
                text=True,
            ).splitlines()
            selected = select(paths)
        except subprocess.CalledProcessError:
            selected = run_all()
    else:
        selected = run_all()
    output = Path(os.environ["GITHUB_OUTPUT"])
    with output.open("a") as handle:
        for name, enabled in selected.items():
            handle.write(f"{name}={str(enabled).lower()}\n")


if __name__ == "__main__":
    main()
