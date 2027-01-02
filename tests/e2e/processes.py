"""Bounded process I/O for the POSIX command-line demo."""

import json
import os
import select
import shutil
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryFile
from time import monotonic
from typing import Optional
from uuid import UUID

import httpx
import nso_client

CLIENT = str(Path(sys.executable).with_name("nso-client"))
PROMPT = b"nso> "
MARKER = "nso-synthetic-"
TIMEOUT = 15


class Child:
    def __init__(self, stack: ExitStack, args: list[str], directory: Path, env: dict[str, str]):
        # A separate anonymous file prevents debug logs from blocking the stdout pipe.
        self.stderr = stack.enter_context(TemporaryFile())  # noqa: SIM115
        self.process = subprocess.Popen(
            args,
            cwd=directory,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self.stderr,
        )
        stack.callback(self.close)
        self.pending = b""

    def errors(self) -> bytes:
        return os.pread(self.stderr.fileno(), 1_000_000, 0)

    def close(self) -> None:
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait(timeout=TIMEOUT)
        assert self.process.stdin and self.process.stdout
        self.process.stdin.close()
        self.process.stdout.close()

    def read_until(self, delimiter: bytes, timeout: float = TIMEOUT) -> bytes:
        assert self.process.stdout
        deadline = monotonic() + timeout
        while delimiter not in self.pending:
            remaining = deadline - monotonic()
            if remaining <= 0 or not select.select([self.process.stdout], [], [], remaining)[0]:
                raise AssertionError("Child timed out waiting for output")
            block = os.read(self.process.stdout.fileno(), 4096)
            if not block:
                raise AssertionError(f"Child exited early ({self.process.poll()})")
            self.pending += block
        result, _, self.pending = self.pending.partition(delimiter)
        return result


class Client(Child):
    queued = 0

    def command(self, text: str) -> list[str]:
        assert self.process.stdin
        self.process.stdin.write((text + "\n").encode())
        self.process.stdin.flush()
        return self.read_until(PROMPT).decode().splitlines()

    def send(self, recipient: str, text: str) -> UUID:
        (line,) = self.command(f"send {recipient} {MARKER}{text}")
        assert line.startswith("Queued ")
        self.queued += 1
        return UUID(line.removeprefix("Queued "))

    def receive(self, *expected: str) -> None:
        lines = self.command("recv")
        wanted = [line.replace(": ", f": {MARKER}", 1) for line in expected]
        if lines != (wanted or ["Inbox empty"]):
            raise AssertionError("Unexpected recipient, sender, order or message content")

    def finish(self, *, eof: bool = False) -> None:
        assert self.process.stdin
        if self.process.stdin.closed:
            return
        if not eof:
            self.process.stdin.write(b"quit\n")
        self.process.stdin.close()
        assert self.process.wait(timeout=TIMEOUT) == 0


class Demo:
    def __init__(self, root: Path, stack: ExitStack, *, profile: str):
        self.profile = profile
        self.encrypted = profile == "prod"
        self.mode = "ENCRYPTED" if self.encrypted else "PLAIN"
        self.stack = stack
        self.root = root
        self.clients: list[Client] = []
        self.devices: set[UUID] = set()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("NSO_")}
        self.env.update(PYTHONUNBUFFERED="1", PYTHONUTF8="1", PYTHONPATH=str(root))
        self.relay = self.launch([str(Path(__file__).with_name("relay_process.py"))])
        port = int(self.relay.read_until(b"\n"))
        url = f"http://127.0.0.1:{port}"
        assert httpx.get(url + "/health", timeout=TIMEOUT, trust_env=False).json() == {
            "status": "ok"
        }

        # Isolate the packaged TOML from the developer's checkout and other test runs.
        package = root / "nso_client"
        shutil.copytree(
            Path(nso_client.__file__).parent,
            package,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        (package / f"{profile}.toml").write_text(
            f'server_url="{url}"\ntimeout_seconds=3\nmax_response_bytes=1000000\n'
            f'log_level="DEBUG"\nencryption_mode="{self.mode}"\n'
        )

    def launch(self, args: list[str]) -> Child:
        return Child(self.stack, [sys.executable, *args], self.root, self.env)

    def start(self, *users: str, batch: int = 3) -> list[Client]:
        started = []
        env = dict(self.env, NSO_CLIENT_PREKEY_BATCH_SIZE=str(batch))
        if self.encrypted:
            subprocess.run(
                [CLIENT, "--env", self.profile, "init-identity", *users],
                cwd=self.root,
                env=env,
                timeout=TIMEOUT,
                check=True,
                capture_output=True,
            )
        for user in users:
            if self.encrypted:
                directory = self.root / ".env.profiles" / user
            else:
                directory = self.root / user
                directory.mkdir()
            client = Client(self.stack, [CLIENT, "--env", self.profile, "chat"], directory, env)
            assert self.mode.encode() in client.read_until(PROMPT)
            (line,) = client.command(f"register {user}")
            prefix = f"Registered {user} ("
            assert line.startswith(prefix) and line.endswith(")")
            device = UUID(line[len(prefix) : -1])
            assert device not in self.devices
            self.devices.add(device)
            self.clients.append(client)
            started.append(client)
        return started

    def claims(self, user: str) -> list[Optional[int]]:
        entries = (self.root / "claims").read_text().splitlines()
        return [key for peer, key in map(json.loads, entries) if peer == user]

    def finish(self) -> None:
        for client in self.clients:
            client.finish()
            if self.encrypted:
                log = client.errors()
                fields = (MARKER.encode(), b'"content"', b'"content_base64"', b"PRIVATE KEY")
                if client.queued and b'"direction": "sent"' not in log:
                    raise AssertionError("Missing encrypted send metadata")
                if any(value in log for value in fields):
                    raise AssertionError("Encrypted client logged private data")
        assert self.relay.process.poll() is None
        observations = self.root / "wire"
        expected = "encrypted" if self.encrypted else "plain"
        count = sum(client.queued for client in self.clients)
        actual = observations.read_text().splitlines() if observations.exists() else []
        if actual != [expected] * count:
            raise AssertionError("Unexpected message count or visibility at the relay")
        if MARKER.encode() in self.relay.errors():
            raise AssertionError("Relay logged a message")
