# End-to-end tests

[Quick start](../README.md#quick-start) · [Architecture](architecture.md) · [Configuration](configuration.md)

Run these commands from the repository root on Linux. The tests start their
own relay and create temporary client profiles. No running demo, local
`.env` files or pre-existing keys are needed.

```sh
uv sync --locked --all-packages
uv run --locked --all-packages pytest -v tests/e2e/test_cli_conversation.py
```

## Reproduce the encrypted demo

The [CLI scenarios](../tests/e2e/test_cli_conversation.py) run once with
`dev` (plain) and once with `prod` (encrypted). Select just the encrypted
five-message exchange with this command.

```sh
uv run --locked --all-packages pytest -v 'tests/e2e/test_cli_conversation.py::test_consecutive_sends_and_direction_changes[prod]'
```

1. Alice and Bob register. Each receives a distinct device UUID.
2. Alice sends A1 and A2. Bob receives both in order with one `recv`.
3. Bob sends B1 and B2. Alice receives both in order.
4. Alice sends A3. Bob receives it, completing the second direction change.

The test checks five distinct message IDs. Alice claims Bob's bundle once.
In encrypted mode Bob learns Alice's reply address from the authenticated
packet, so he makes no claim. In plain mode he claims Alice's bundle once.
The [sequence diagram](architecture.md#follow-an-encrypted-message) shows
how this maps to the protocol.

## Other CLI scenarios

| Scenario | What the test checks |
| --- | --- |
| Round trip | Alice sends Unicode text. Bob drains once, finds the next drain empty and replies. Alice receives his reply. |
| Five interleaved mailboxes | Alice sends to Bob and Carol. Bob and Carol send to Dave. Eve receives nothing. Replies go to the correct peers and all queues end empty. |
| Pre-key exhaustion | Alice and Carol claim distinct keys from Bob's two-key batch. Dave gets a bundle without a one-time key. Bob receives all three messages and replies to Dave. |
| Large mailbox | Two messages fit separately within the client's 1,000,000-byte limit. Bob receives them in order across two drains and replies on the same session. |
| Unknown peer | Alice gets an error before Bob registers. A later explicit send succeeds after registration. |
| Process lifecycle | EOF closes a client cleanly. The harness detects an early child exit and cleans up a child that misses its startup deadline. |

## What the tests observe

The [fixture](../tests/e2e/conftest.py) creates a fresh temporary directory
for each scenario. The [process harness](../tests/e2e/processes.py) removes
inherited `NSO_` variables, starts a relay on an OS-assigned loopback port,
checks `/health` and launches separate CLI processes. It uses a temporary
client TOML with DEBUG logging in both modes.

The [test relay](../tests/e2e/relay_process.py) runs the Flask application
with an in-memory repository. Test-only hooks check registration fields,
record which one-time key IDs were served and inspect accepted envelopes.
The harness compares the number of observations with successful sends.
It looks for a synthetic marker in plain payloads and checks encrypted
packet fields and the absence of that marker in ciphertext. It also checks
relay logs and encrypted client logs for unexpected content.

These checks catch accidental disclosure of the test text. For key derivation,
authentication failures and state transitions, see the [protocol tests](../packages/protocol/tests/test_encrypted.py).
The [repository tests](../apps/server/tests/test_repository.py) exercise
concurrent claims and drains independently of the CLI.

## Development checks

Install the local Ruff and mypy Git hooks with
`uv run --locked --all-packages pre-commit install`.

```sh
uv run --locked --all-packages ruff check .
uv run --locked --all-packages ruff format --check .
uv run --locked --all-packages mypy
uv run --locked --all-packages pytest
```
