# nso

A small educational Python monorepo exploring end-to-end encrypted messaging with
client-side session establishment and ratcheting. **Not production cryptography.**

## Status

The relay provides a health check. The client supports `version`, `-h` and
`--help`. Client help works without configuration.

## Quick start

Install Python 3.12 and uv. Run the relevant commands from the repository
root on each machine. Each application needs only its own configuration.

### Relay machine

```sh
uv run --locked --package nso-server nso-server
```

Check the relay from a second terminal on that
machine using `curl http://127.0.0.1:8000/health`.

### Client machine

```sh
cp -i apps/client/.env.example apps/client/.env
uv run --locked --package nso-client nso-client version
```

The example URL points to the client machine itself. For separate machines,
set `NSO_CLIENT_SERVER_URL` to the reachable relay URL. The current `version`
command validates configuration without contacting the relay. Keep the
development server on loopback and use a tunnel for remote testing.

## Command-line help

```console
$ nso-client -h
 Usage: nso-client [OPTIONS] COMMAND [ARGS]...

 NSO educational encrypted messaging client.

╭─ Options ────────────────────────────────────────────────────────────────────────────╮
│ --install-completion          <bool>  Install completion for the current shell.      │
│ --show-completion             <bool>  Show completion for the current shell, to copy │
│                                       it or customize the installation.              │
│ --help                -h      <bool>  Show this message and exit.                    │
╰──────────────────────────────────────────────────────────────────────────────────────╯
╭─ Commands ───────────────────────────────────────────────────────────────────────────╮
│ version  Show the client version.                                                    │
╰──────────────────────────────────────────────────────────────────────────────────────╯
```

## Local configuration

From the workspace root the client loads `apps/client/.env`. When running from
the client directory or a standalone installation, place `.env` in the working
directory. Process environment variables take precedence. All client settings
are required for `nso-client version`.

- Set `NSO_CLIENT_LOG_LEVEL` to `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL`.
- Set `NSO_CLIENT_SERVER_URL` to the relay HTTP or HTTPS URL,
  `NSO_CLIENT_TIMEOUT_SECONDS` to a finite positive number and
  `NSO_CLIENT_PREKEY_BATCH_SIZE` to a positive integer. These settings are
  reserved for the planned transport and registration commands.

Keep private keys, messages and session secrets out of configuration files.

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

## References

- [Signal X3DH specification](https://signal.org/docs/specifications/x3dh/)
- [Signal Double Ratchet specification](https://signal.org/docs/specifications/doubleratchet/)
- [WhatsApp encryption overview](https://www.whatsapp.com/security/WhatsApp-Security-Whitepaper.pdf)

Original educational work. No affiliation with Signal or WhatsApp. Do not use
this implementation to protect real communications.
