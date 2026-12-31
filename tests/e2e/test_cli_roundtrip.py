"""Exercise the actual terminal entry point over loopback HTTP."""

import asyncio
import re
import shutil
import sys
from contextlib import suppress


async def _read_until(process: asyncio.subprocess.Process, pattern: str) -> re.Match[str]:
    assert process.stdout is not None
    output: list[str] = []
    async with asyncio.timeout(15):
        while True:
            line = await process.stdout.readline()
            if not line:
                raise AssertionError(f"process exited before {pattern!r}: {''.join(output)}")
            text = line.decode("utf-8", errors="replace")
            output.append(text)
            if match := re.search(pattern, text):
                return match


async def _write(process: asyncio.subprocess.Process, message: str) -> None:
    assert process.stdin is not None
    process.stdin.write((message + "\n").encode("utf-8"))
    await process.stdin.drain()


async def _stop(process: asyncio.subprocess.Process) -> None:
    if process.returncode is None:
        with suppress(ProcessLookupError):
            process.terminate()
        try:
            await asyncio.wait_for(process.wait(), 5)
        except TimeoutError:
            process.kill()
            await process.wait()


def test_two_cli_processes_exchange_messages() -> None:
    async def check() -> None:
        cli = shutil.which("nso-client")
        assert cli is not None
        processes: list[asyncio.subprocess.Process] = []
        try:
            server = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "uvicorn",
                "nso_server.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                "0",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            processes.append(server)
            match = await _read_until(server, r"http://127\.0\.0\.1:(\d+)")
            address = f"http://127.0.0.1:{match.group(1)}"

            async def launch(user: str, peer: str) -> asyncio.subprocess.Process:
                process = await asyncio.create_subprocess_exec(
                    cli,
                    "chat",
                    "--user",
                    user,
                    "--peer",
                    peer,
                    "--server",
                    address,
                    "--prekeys",
                    "2",
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT,
                )
                processes.append(process)
                await _read_until(process, f"{user} registered")
                return process

            alice = await launch("alice", "bob")
            bob = await launch("bob", "alice")
            await _write(alice, "hello Bob")
            await _read_until(bob, r"alice: hello Bob")
            await _write(bob, "hello Alice")
            await _read_until(alice, r"bob: hello Alice")
            for process in (alice, bob):
                await _write(process, "/quit")
                assert await asyncio.wait_for(process.wait(), 10) == 0
        finally:
            for process in reversed(processes):
                await _stop(process)

    asyncio.run(check())
