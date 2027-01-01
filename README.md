# nso

A small educational Python monorepo exploring end-to-end encrypted messaging with
client-side session establishment and ratcheting. **Not production cryptography.**

## Status

Project bootstrap only. The relay health endpoint and client command-line entry
point are present; registration, sessions, encryption, ratcheting and messaging
are not implemented yet.

## Quick start

Prerequisites: Python 3.12 and uv.

```sh
uv sync --all-packages
uv run --package nso-server nso-server
# In another terminal:
uv run --package nso-client nso-client version
```

## Development

Install the local Ruff and mypy Git hooks with
`uv run --locked --all-packages pre-commit install`.

```sh
uv run --all-packages ruff check .
uv run --all-packages ruff format --check .
uv run --all-packages mypy
uv run --all-packages pytest
```

## Architecture

- `apps/client`: CLI, session management and transport orchestration.
- `apps/server`: public-key directory and ciphertext relay (no private keys).
- `packages/protocol`: client-side cryptographic state and protocol logic.
- `packages/contracts`: shared public wire representations only.
- `tests/e2e`: cross-component tests.

See [architecture](docs/architecture.md) and [threat model](docs/threat-model.md).

## References

- [Signal X3DH specification](https://signal.org/docs/specifications/x3dh/)
- [Signal Double Ratchet specification](https://signal.org/docs/specifications/doubleratchet/)
- [WhatsApp encryption overview](https://www.whatsapp.com/security/WhatsApp-Security-Whitepaper.pdf)

Original educational work. No affiliation with Signal or WhatsApp. Do not use
this implementation to protect real communications.
