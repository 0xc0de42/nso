# Configuration and logging

[Quick start](../README.md#quick-start) · [Architecture](architecture.md) · [Test flows](testing.md)

## Selecting a profile

Both applications check `--env` first, then the process environment, then
the local `.env`. Empty or invalid selectors fail validation. The examples
in the quick start select `prod` explicitly because both example files select `dev`.

| Application | Selector | File when launched from the repository root | If omitted |
| --- | --- | --- | --- |
| [Client](../apps/client/src/nso_client/startup/env.py) | `NSO_CLIENT_ENV` | `apps/client/.env` | `prod` |
| [Server](../apps/server/src/nso_server/startup/env.py) | `NSO_SERVER_ENV` | `apps/server/.env` | `prod` |

Outside the workspace, each application reads `.env` from its working
directory. This is how Alice and Bob select different identities with the
same installed executable. Process variables still take precedence.

| Profile | Client settings | Server settings | Log level |
| --- | --- | --- | --- |
| `prod` | [ENCRYPTED](../apps/client/prod.toml), required | [prod.toml](../apps/server/prod.toml) | INFO |
| `dev` | [PLAIN](../apps/client/dev.toml), synthetic local tests only | [dev.toml](../apps/server/dev.toml) | DEBUG |

The TOML files supply the connection settings, limits, logging level and
client encryption mode. The CLI selects a profile as a whole. A missing or
invalid file stops startup. Both applications support `-h`, `--help` and
`--version` without loading configuration.

## Client identities

Set `NSO_CLIENT_PREKEY_BATCH_SIZE` to a positive integer in the process
environment or client `.env`. Both modes require it. The [example](../apps/client/.env.example)
uses `1000`. There is no code default.

From the repository root, create any additional users in one command.

```sh
uv run --locked --package nso-client nso-client --env prod init-identity carol dave eve
```

Each user gets an owner-only directory under `apps/client/.env.profiles/`.
The command writes `identity.key` (X25519 agreement), `signing.key` (Ed25519
signatures) and a separate `.env` with the user ID, relative key paths, selected
profile and configured batch size. It refuses existing profiles. To add users,
pass only new names. The shared client and relay configuration stay unchanged.

These local PKCS#8 PEM keys are **unencrypted on disk**. On Linux the directories
use mode `0700` and files use `0600`. The local demo runs both clients under the same
OS account. Keep them out of Git, logs and archives. For independent devices,
run the command separately on each device with just its own user ID.

To validate Alice's settings, run the installed client from her directory.
The `version` command checks configuration and file paths. It does not register
a device, transmit credentials or start an encrypted session.

```sh
client="$PWD/.venv/bin/nso-client"
(cd apps/client/.env.profiles/alice && "$client" version)
```

Each generated `.env` contains the selected profile, a copy of the batch
size and three identity settings. Alice's entries look like this.

```dotenv
NSO_CLIENT_IDENTITY__USER_ID=alice
NSO_CLIENT_IDENTITY__AGREEMENT_KEY=identity.key
NSO_CLIENT_IDENTITY__SIGNING_KEY=signing.key
```

Changing `apps/client/.env` later leaves existing user profiles untouched.
The [chat startup code](../apps/client/src/nso_client/startup/messaging.py)
loads the two key files and checks their types before opening the relay
connection. A missing or invalid identity stops encrypted chat.

## Connection settings and limits

Both profiles use `127.0.0.1:8000` and a client timeout of 10 seconds.
To change ports, edit `port` in the selected server TOML and `server_url`
in the matching client TOML. Update the health check URL as well.

Each server profile requires a positive integer `max_mailbox_size`. Both set
it to 1000 queued envelopes per device. Once full, enqueue returns HTTP 409
with `mailbox_full` until the recipient drains the mailbox. This counts
messages, not bytes. The relay imposes no separate pre-key batch limit.

Both profiles set `max_response_bytes` to 8388608 (8 MiB). It applies to
the decoded HTTP body, including errors. The client advertises this limit
when it registers. The minimum accepted setting is 1024 bytes. Use the
default for the demo so setup headers and message text fit comfortably.

Each `recv` removes one FIFO batch. The relay counts the encoded envelopes,
commas and outer JSON object. If the next envelope would exceed the budget,
it stays queued for the next `recv`. An envelope too large to fit on its own
is rejected at enqueue with HTTP 413 (`message_too_large`). As with a full
mailbox, the encrypted sender stops that conversation after the failed enqueue.

An interrupted response can still lose a batch. The client reports an
uncertain outcome for oversized or malformed replies and timeouts. Only a
validated rejection with matching HTTP status supplies a public error code.
The client never automatically repeats a request.

## Local plain conversation

Start a fresh server with `uv run --locked --package nso-server nso-server --env dev`.
In each of two other terminals run the following from the repository root
and use the same commands in the [conversation table](../README.md#exchange-messages).

```sh
uv run --locked --package nso-client nso-client --env dev chat
```

Only use synthetic messages. The [plain service](../apps/client/src/nso_client/messaging.py)
uses placeholder public fields, caches a peer UUID after its first claim and
passes message bytes through unchanged. Bob makes his own claim to reply.
Plain clients log contents and accept only a local relay host (`127.0.0.1`,
`[::1]` or `localhost`). No identity files are required. Keep the plain and
encrypted demos on separate fresh relays.

## Logging

Each application uses one named logger per process, supplied by its runtime
configuration alongside immutable settings. The selected TOML profile controls
the log level. Configure logging during startup before starting worker threads.
Repeated sequential setup reuses the logger and handler and applies the latest
validated level. Concurrent setup and reconfiguration during worker execution
are unsupported. Help and version flags do not initialize logging. The shared `nso-logging` package handles setup
and emits single-line JSON to stderr with UTC timestamps, severity and app name.

Both startup modules obtain their named logger through `nso_logging.get_logger`.
The relay and client use the shared `ApplicationLogger` interface. CLI help,
version output and startup diagnostics remain separate from application logs.

The server records the registered Flask endpoint and HTTP status after each
request. Unmatched routes use `unmatched`. This keeps user IDs, paths, query
parameters, headers and bodies out of access events. For example, draining an
unknown user's mailbox produces an event like this.

```json
{"timestamp":"2027-01-01T12:00:00+00:00","level":"INFO","logger":"nso.server","event":"http_request","endpoint":"relay.drain_messages","status":404}
```

The server CLI suppresses Werkzeug's raw access lines. Flask and Werkzeug
warnings and errors report only the source and severity alongside the usual
log metadata. This omits exception messages and tracebacks, so reproducing
unexpected failures may require a debugger. External WSGI servers manage
their own access logs. Client runtime setup silences HTTPX and HTTP Core
diagnostics even when the application runs at DEBUG.

Client code uses `runtime.messages.sent(message_id, payload)` and
`runtime.messages.received(message_id, payload)` for message events. In `PLAIN`
mode these include full readable content plus lossless base64 for binary data.
In `ENCRYPTED` mode they contain only direction, message ID and byte count,
even at DEBUG level. Content is excluded before a log record is created.
Use the active runtime's message logger after configuration changes. Both modes
use the configured log level. Message events are emitted at INFO.

The relay shares logging infrastructure but has no plaintext logging mode.
Never pass keys, credentials, session secrets or message bodies to ordinary
logger calls. Plain content logging is for synthetic debugging fixtures.
The prompt displays received text to the user. The messaging service
logs successful sends and complete received batches through the client message logger.
