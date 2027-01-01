# nso

A small educational Python monorepo exploring end-to-end encrypted messaging with
client-side session establishment and ratcheting. **Not production cryptography.**

## Status

With the example configuration, the Flask relay serves `GET /health` on `127.0.0.1:8000`. The four messaging
routes return sample success responses and store nothing.
Both applications support `--env`, `--version` and `--help` (`-h`).
Help and version flags work without a local configuration file.

## Quick start

Install Python 3.12 and uv. Run the relay from the repository root.

```sh
uv run --locked --package nso-server nso-server --env dev
```

The application logger writes the public settings of the selected profile to
stderr at INFO level.

```text
{"timestamp":"2027-01-01T12:00:00+00:00","level":"INFO","logger":"nso.server","message":"nso-server 0.1.0 | env=dev host=127.0.0.1 port=8000 log_level=DEBUG"}
```

Before running client commands that load configuration, copy
`apps/client/.env.example` to `apps/client/.env` if it does not exist. For an
existing file, add `NSO_CLIENT_PREKEY_BATCH_SIZE=1000`.

In another terminal, check the relay and client.

```sh
curl http://127.0.0.1:8000/health
uv run --locked --package nso-server nso-server --version
uv run --locked --package nso-client nso-client --version
uv run --locked --package nso-client nso-client --env dev version
```

The existing client `version` command validates the selected configuration
without contacting the relay. The `--version` flag prints the installed
package version directly.

Each application uses one named logger per process, supplied by its runtime
configuration alongside immutable settings. The selected TOML profile controls
the log level. Configure logging during startup before starting worker threads.
Repeated sequential setup reuses the logger and handler and applies the latest
validated level. Concurrent setup and reconfiguration during worker execution
are unsupported. Help and version flags do not initialize logging. The shared `nso-logging` package handles setup
and emits single-line JSON to stderr with UTC timestamps, severity and app name.

Client code uses `runtime.messages.sent(message_id, payload)` and
`runtime.messages.received(message_id, payload)` for message events. In `PLAIN`
mode these include full readable content plus lossless base64 for binary data.
In `ENCRYPTED` mode they contain only direction, message ID and byte count,
even at DEBUG level. Content is excluded before a log record is created.
Use the active runtime's message logger after configuration changes. Both modes
respect the profile's log level; message events are INFO events.

The relay shares logging infrastructure but has no plaintext logging mode.
Never pass keys, credentials, session secrets or message bodies to ordinary
logger calls. Plain content logging is for synthetic debugging fixtures.
Message exchange remains unimplemented; this API is ready for those call sites
and does not itself send or receive messages. Structured output alone is not
a guarantee of production security.

## Profiles

Choose `dev` or `prod` with `--env`. The flag takes precedence over the process
environment, which takes precedence over the application’s local `.env` file.
An empty or invalid selector stops startup.

| Application | Local file | Example | If omitted |
| --- | --- | --- | --- |
| [Client](apps/client/src/nso_client/startup/config.py) | `apps/client/.env` | `NSO_CLIENT_ENV=dev` | `prod` |
| [Server](apps/server/src/nso_server/startup/config.py) | `apps/server/.env` | `NSO_SERVER_ENV=dev` | Startup fails |

From an application directory or standalone installation, place the selector in
`.env` in the working directory. Each app stores nonsecret settings in its
root `dev.toml` and `prod.toml`. Its `startup/config.py` selects and validates
the complete profile. Installed wheels include both files. Both profiles use
loopback on port 8000. The client pre-key batch size is supplied separately
through the environment. Other profile settings cannot be overridden through
CLI flags or `.env`. Deployment secrets belong in the gitignored `.env` when needed.
Missing or malformed profiles stop startup without falling back to another file.

The client requires a positive integer `NSO_CLIENT_PREKEY_BATCH_SIZE`.
The process environment takes precedence over `apps/client/.env` (or the
working-directory `.env` when running outside the workspace). The example
file starts at `1000`; this is an explicit setting, with no code default.

```dotenv
NSO_CLIENT_ENV=dev
NSO_CLIENT_PREKEY_BATCH_SIZE=1000
```

Missing, empty, zero, negative or non-integer values stop client startup.
Remove `prekey_batch_size` from any older TOML profiles. The setting applies
to both dev and prod, and is preserved when `--env` selects a profile. Help
and `--version` still work without it. Key generation is not implemented yet;
this change supplies the validated batch size for that future operation.

| Profile | Logging | Client encryption mode |
| --- | --- | --- |
| `dev` | `DEBUG` | `PLAIN` reserved for synthetic test fixtures |
| `prod` | `INFO` | `ENCRYPTED` required |

Neither app currently needs a deployment credential. Keep private keys, messages
and session secrets out of configuration files and logs.

The [MessageEncryption interface](packages/protocol/src/nso_protocol/encryption.py)
defines how a client session will encrypt and decrypt messages. Neither mode implements
message exchange yet. Selecting `prod` does not make this prototype production-ready.

## Command-line help

```console
$ nso-client --help
 Usage: nso-client [OPTIONS] COMMAND [ARGS]...

╭─ Options ────────────────────────────────────────────────────────────────────────────╮
│ --env              <dev|prod>  Select a profile. Uses NSO_CLIENT_ENV, then prod.     │
│ --version          <bool>      Show the client version.                              │
│ --help     -h      <bool>      Show this message and exit.                           │
╰──────────────────────────────────────────────────────────────────────────────────────╯
╭─ Commands ───────────────────────────────────────────────────────────────────────────╮
│ version  Show the client version.                                                    │
╰──────────────────────────────────────────────────────────────────────────────────────╯
```

```console
$ nso-server --help
usage: nso-server [-h] [--env {dev,prod}] [--version]

Start the NSO development relay.

options:
  -h, --help        show this help message and exit
  --env {dev,prod}  Select a profile. Required if NSO_SERVER_ENV is unset.
  --version         Show the server version.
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
- [`packages/contracts`](packages/contracts/README.md) defines the shared JSON
  requests, responses and public errors.
- `packages/logging`: shared logger setup, JSON formatting and client message-log policy.
- [`packages/http`](packages/http/README.md): typed synchronous HTTP transport,
  explicit errors, timeout and response-size policy, and JSON decoding.
- `tests/e2e`: cross-component tests.

## Future tasks

- Add async HTTP support for automatic polling while the user types or sends
  messages, with coordinated session updates and clean task cancellation.
- Add WebSocket support for server-pushed message delivery. Keep these transport
  improvements optional; synchronous HTTP with explicit receiving satisfies
  the current exercise.
- Add server-side rate limiting for pre-key bundle claims to reduce malicious
  depletion of another user's one-time pre-keys. Consider limits per requester
  and target user, and reject rate-limited claims before consuming a pre-key.
- Add one-time pre-key replenishment when needed. For the initial implementation,
  use the configured initial batch without automatic replenishment or adaptive
  batch sizing.
- Add a PostgreSQL storage adapter so public key bundles and queued envelopes
  survive restarts and multiple relay instances can share the same state.
  Use transactions to keep one-time pre-key claims and mailbox drains atomic
  across instances.

## References

- [Signal X3DH specification](https://signal.org/docs/specifications/x3dh/)
- [Signal Double Ratchet specification](https://signal.org/docs/specifications/doubleratchet/)
- [WhatsApp encryption overview](https://www.whatsapp.com/security/WhatsApp-Security-Whitepaper.pdf)

Original educational work. No affiliation with Signal or WhatsApp. Do not use
this implementation to protect real communications.
