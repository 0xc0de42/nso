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

The `version` command validates the client configuration without connecting
to the relay. For a remote relay, use a tunnel to its loopback address.

## Profiles and overrides

Select the client profile in the process environment or the following file.

| File | Example contents | Profile files |
| --- | --- | --- |
| `apps/client/.env` | `NSO_CLIENT_ENV=dev` | [dev](apps/client/dev.toml) · [prod](apps/client/prod.toml) |

From an application directory or standalone installation, put the selector in
`.env` in the working directory. The process environment takes precedence over
the file. The selector must be `dev` or `prod`. There is no implicit profile.

The client keeps its TOML files beside its own `pyproject.toml`. Installed wheels
include a copy of both profiles. The `src/nso_client/startup/` package handles
configuration for the client entry point.

The application reads the selected TOML file, applies explicit CLI options,
then validates the combined settings. Put client options before the command.
For example, override the client URL for one command.

```sh
NSO_CLIENT_ENV=dev uv run --locked --package nso-client nso-client --server-url http://127.0.0.1:8100 version
```

Both profiles use loopback for local testing. The client profile specifies the
relay URL, timeout in seconds, pre-key batch size and `encryption_mode`.
Each client profile also specifies a log level.

| Profile | Logging | Client encryption mode |
| --- | --- | --- |
| `dev` | `DEBUG` | `PLAIN` reserved for synthetic test fixtures |
| `prod` | `INFO` | `ENCRYPTED` required |

The [MessageProtection interface](packages/protocol/src/nso_protocol/protection.py)
defines how a client session will seal and open messages. Neither mode implements
message exchange yet. The CLI cannot override the encryption mode. Selecting
`prod` does not make this prototype production-ready. Keep private keys,
messages and session secrets out of configuration files.

## Command-line help

```console
$ nso-client -h
 Usage: nso-client [OPTIONS] COMMAND [ARGS]...

╭─ Options ────────────────────────────────────────────────────────────────────────────╮
│ --server-url                  <str>    Relay HTTP or HTTPS URL.                      │
│ --timeout-seconds             <float>  Request timeout in seconds.                   │
│ --log-level                   <str>    Client logging level.                         │
│ --prekey-batch-size           <int>    Number of one-time pre-keys per batch.        │
│ --install-completion          <bool>   Install completion for the current shell.     │
│ --show-completion             <bool>   Show completion for the current shell, to     │
│                                        copy it or customize the installation.        │
│ --help                -h      <bool>   Show this message and exit.                   │
╰──────────────────────────────────────────────────────────────────────────────────────╯
╭─ Commands ───────────────────────────────────────────────────────────────────────────╮
│ version  Show the client version.                                                    │
╰──────────────────────────────────────────────────────────────────────────────────────╯

 Select a profile with NSO_CLIENT_ENV=dev or prod.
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

## References

- [Signal X3DH specification](https://signal.org/docs/specifications/x3dh/)
- [Signal Double Ratchet specification](https://signal.org/docs/specifications/doubleratchet/)
- [WhatsApp encryption overview](https://www.whatsapp.com/security/WhatsApp-Security-Whitepaper.pdf)

Original educational work. No affiliation with Signal or WhatsApp. Do not use
this implementation to protect real communications.
