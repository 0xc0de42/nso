# NSO messaging

[Run two clients](#chat-in-two-terminals) against one local Flask relay to
exchange synthetic messages in both directions. Each client registers a
device, looks up its peer and drains its inbox on demand.

**Plain mode only.** The relay can read the messages and the client logs
their contents. Sender names are unverified. Use synthetic data only.
Encrypted sessions are unavailable.

[Process and design](#process-and-design) · [Known gaps](#known-gaps-and-limitations) · [Configuration](#profiles) · [Tests](#development)

## Build from a clean checkout

Install Python 3.12 and uv. From the root of a clean checkout of this revision,
run these commands in a POSIX shell. The sync builds and installs all workspace
packages into `.venv` using the pinned dependencies in `uv.lock`.

```sh
uv sync --locked --all-packages
cp apps/client/.env.example apps/client/.env
cp apps/server/.env.example apps/server/.env
```

On an existing checkout, preserve your local files and add any missing
[profile settings](#profiles) instead of copying over them.

## Create local client identities

After setting the client batch size, run this once from the repository root
to prepare five local test identities. The relay can remain offline.

```sh
uv run --locked --package nso-client nso-client --env prod init-identity alice bob carol dave eve
```

Each user gets an owner-only directory under `apps/client/.env.profiles/`.
The command writes `identity.key` (X25519 agreement), `signing.key` (Ed25519
signatures) and a separate `.env` with the user ID, relative key paths, selected
profile and configured batch size. It refuses existing profiles. To add users,
pass only new names. The shared client and relay configuration stay unchanged.

These local PKCS#8 PEM keys are **unencrypted on disk**. On Linux the directories
use mode `0700` and files use `0600`. All five demo identities share the same
OS account. Keep them out of Git, logs and archives. For independent devices,
run the command separately on each device with just its own user ID.

To validate Alice's settings, run the installed client from her directory.
The `version` command checks configuration and file paths. It does not register
a device, transmit credentials or start an encrypted session.

```sh
client="$PWD/.venv/bin/nso-client"
(cd apps/client/.env.profiles/alice && "$client" version)
```

The local plain demo below still uses synthetic keys and needs no identity files.

## Run the applications separately

In terminal 1, start the Flask development server. If port 8000 is busy,
choose a free port in `apps/server/dev.toml` and update the health check and
`server_url` in `apps/client/dev.toml` to match.

```sh
uv run --locked --package nso-server nso-server --env dev
```

The application logger writes the public settings of the selected profile to
stderr at INFO level.

```text
{"timestamp":"2027-01-01T12:00:00+00:00","level":"INFO","logger":"nso.server","message":"nso-server 0.1.0 | env=dev host=127.0.0.1 port=8000 log_level=DEBUG max_mailbox_size=1000"}
```

In terminal 2, check the relay and client. The health check should return
`{"status":"ok"}`. Keep the server running for the example.

```sh
curl http://127.0.0.1:8000/health
uv run --locked --package nso-server nso-server --version
uv run --locked --package nso-client nso-client --version
uv run --locked --package nso-client nso-client --env dev version
```

The existing client `version` command validates the selected configuration
without contacting the relay. The `--version` flag prints the installed
package version directly.

## Chat in two terminals

Keep the server running in terminal 1. In **both terminal 2 and terminal 3**,
run the following command from the repository root.

```sh
uv run --locked --package nso-client nso-client --env dev chat
```

Enter these commands at the `nso>` prompts in row order. JSON diagnostics
appear on stderr alongside the prompt.

| Step | Terminal 2 (Alice) | Terminal 3 (Bob) | Expected result |
| --- | --- | --- | --- |
| 1 | `register alice` | | Alice gets a device ID |
| 2 | | `register bob` | Bob gets a device ID |
| 3 | `send bob hello` | | Alice gets a queue receipt |
| 4 | | `recv` | `alice: hello` |
| 5 | | `recv` | `Inbox empty` |
| 6 | | `send alice hi` | Bob gets a queue receipt |
| 7 | `recv` | | `bob: hi` |
| 8 | `quit` | `quit` | Both clients close their connections |

The [prompt](apps/client/src/nso_client/chat.py) takes the rest of a
`send` line as message text. Quotes are literal. Each `recv` drains all
waiting messages once. EOF or Ctrl+C also closes the client. Restart the
relay and both clients before repeating the demo with the same names.

## Run the HTTP conversation

Run this block in terminal 2 against a fresh local dev relay. Restart the
server before repeating the demo because registrations persist for its
lifetime and registering the same name again returns 409. Use synthetic data
only. The client prints JSON diagnostics to stderr.

```sh
uv run --locked --all-packages python - <<'PY'
from nso_client.startup.config import load_runtime_config
from nso_client.startup.env import Profile
from nso_client.startup.messaging import open_messaging

runtime = load_runtime_config(Profile.DEV)
with open_messaging(runtime) as a, open_messaging(runtime) as b:
    alice, bob = a.unwrap(), b.unwrap()
    alice.register("alice").unwrap()
    bob.register("bob").unwrap()

    alice.send("bob", b"Hello Bob!").unwrap()
    (first,) = bob.receive().unwrap()
    print(f"{first.sender_id} → bob: {first.payload.decode()}")
    assert bob.receive().unwrap() == ()

    bob.send("alice", b"Hello Alice!").unwrap()
    (reply,) = alice.receive().unwrap()
    print(f"{reply.sender_id} → alice: {reply.payload.decode()}")
PY
```

Expected output

```text
alice → bob: Hello Bob!
bob → alice: Hello Alice!
```

Each [messaging service](apps/client/src/nso_client/messaging.py) registers once
and caches each peer's device UUID after the first successful claim. Subsequent
sends to that peer consume no additional one-time keys. A claim with an exhausted
batch still supplies the device address. Plain mode trusts the claimed sender
and provides no authentication.

The [runtime factory](apps/client/src/nso_client/startup/messaging.py) opens one
HTTP pool per client and closes it on exit. It accepts only `dev` with `PLAIN`
and a relay host of `127.0.0.1`, `[::1]` or `localhost`. Encrypted mode returns
an error before connecting.

## Process and design

I started with the smallest observable round trip, Alice sending once and Bob
replying. I defined the [JSON contracts](packages/contracts/README.md) first so
the client and server would agree on what a device, claim and receipt mean.
I then separated the [HTTP transport](packages/http/README.md) from the
[storage operations](apps/server/src/nso_server/repository/interface.py).
That lets me test transport errors and concurrent delivery independently of
key generation or session state.

The hardest design question was when a request changes state. For example,
two callers could read Bob's last one-time key before either removes it.
Making claim a single repository operation gives one caller the key and the
other an exhausted bundle. A similar race occurs when a send arrives during
a drain. The message must appear in the current batch or the next one,
exactly once. The [repository tests](apps/server/tests/test_repository.py)
exercise both races with concurrent callers.

### Follow a message through the source

The diagram traces the calls made by the example. Each arrow to the repository
corresponds to one operation in the [Python protocol](apps/server/src/nso_server/repository/interface.py).

```mermaid
sequenceDiagram
    participant A as Alice
    participant R as RelayRepository
    participant B as Bob
    A->>R: register_device(alice)
    R-->>A: Alice's device UUID
    B->>R: register_device(bob)
    R-->>B: Bob's device UUID
    A->>R: claim_bundle(bob)
    R-->>A: Bob's device UUID, public bundle and one key
    A->>R: enqueue_message(Hello Bob!)
    R-->>A: Queued with Alice's message UUID
    B->>R: drain_messages(bob)
    R-->>B: Hello Bob!
    B->>R: drain_messages(bob)
    R-->>B: Empty batch
    B->>R: claim_bundle(alice)
    R-->>B: Alice's device UUID, public bundle and one key
    B->>R: enqueue_message(Hello Alice!)
    R-->>B: Queued with Bob's message UUID
    A->>R: drain_messages(alice)
    R-->>A: Hello Alice!
```

| HTTP operation | Repository behavior |
| --- | --- |
| `POST /v1/devices` | [RegisterDevice](packages/contracts/src/nso_contracts/requests.py) carries the public identity and signing keys, a signed pre-key, its signature and a batch of one-time public keys. Registration assigns one device UUID per user. A duplicate leaves the original mailbox intact. |
| `POST /v1/bundles/<user_id>/claim` | Return the reusable public fields and consume one key. Because a claim changes state, it uses POST. Exhaustion leaves the directory entry available. |
| `POST /v1/messages` | Check the sender, recipient and destination device. Append the [envelope](packages/contracts/src/nso_contracts/shared.py) to the recipient's mailbox and echo the sender's message UUID. The receipt confirms queueing only. |
| `POST /v1/messages/<user_id>/drain` | Return all waiting envelopes in arrival order and clear the mailbox. One manual receive corresponds to one drain. |

The example resolves each peer once. Bob needs Alice's device UUID to reply
because the envelope identifies the sender by username. In an established
encrypted session, a reply should reuse the session without consuming a fresh
pre-key for every message.

### Why these boundaries

- **Client.** The [Typer entry point](apps/client/src/nso_client/main.py)
  loads validated settings. The [relay API](apps/client/src/nso_client/relay_api.py)
  reuses one HTTP connection pool per context. It checks the expected status,
  claimed user, enqueue receipt and every drained destination. A single wrong
  recipient or device invalidates the entire batch. Manual receiving fits synchronous HTTP and keeps
  command order explicit. Each service owns its registration
  and peer addresses for the lifetime of its HTTP pool. The [encryption interface](packages/protocol/src/nso_protocol/encryption.py)
  belongs on the client so the relay never needs private keys or session secrets.
- **Server.** [Flask routes](apps/server/src/nso_server/routes.py) handle HTTP
  status codes, input validation and serialization. The [relay service](apps/server/src/nso_server/relay.py)
  converts repository results into public responses and logs successful
  operations using only event names, message IDs and counts. The [app factory](apps/server/src/nso_server/main.py)
  receives a repository and logger. Each server run has its own in-memory state.
- **Storage.** The [in-memory adapter](apps/server/src/nso_server/repository/memory.py)
  keeps reusable public fields frozen. A deque lets each claim remove the
  first key efficiently. A list fits the mailbox because sends append and a
  drain takes the entire batch. Each repository has three locks. One protects
  the device registry, one protects all pre-key queues and one protects all
  mailboxes. Registrations never replace or remove a device, so operations
  release the registry lock before taking a queue lock. A claim can proceed
  during a drain, even for the same user.
- **Transport.** The HTTP adapter makes one attempt. A timeout can occur
  after a claim, enqueue or drain has succeeded. An automatic retry could
  consume another key or duplicate a message. A lost drain response can lose
  the batch even though the server handled the request correctly.

## Known gaps and limitations

- **Manual delivery.** Each client waits for a `recv` command. There is no
  background polling. A client that exits loses its registration state.
- **Encryption.** The sample bytes have no cryptographic meaning. Base64 is
  reversible. Encrypted registration, signature verification, initial secret
  derivation, separate sending and receiving chains, authenticated message
  encryption and the DH ratchet are all missing. The envelope still needs a
  way to carry session establishment and ratchet information. The shared
  models have separate identity and signing fields to allow X25519 agreement
  and Ed25519 signing as permitted by the exercise.
- **Identity and delivery.** Checking that a user and device exist does not
  authenticate a sender or authorize mailbox access. The exercise assumes
  one device per user and ordered, lossless delivery. There are no delivery
  acknowledgements, retransmissions or out-of-order handling.
- **Lifetime.** The directory and queues disappear with the repository.
  Separate server processes cannot share this memory. Durable storage and
  pre-key replenishment are outside the exercise.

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
respect the profile's log level; message events are INFO events.

The relay shares logging infrastructure but has no plaintext logging mode.
Never pass keys, credentials, session secrets or message bodies to ordinary
logger calls. Plain content logging is for synthetic debugging fixtures.
The HTTP example prints received synthetic text to stdout. The messaging service
logs successful sends and complete received batches through the client message logger.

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

Each server profile requires a positive integer `max_mailbox_size`. Both set
it to 1000 queued envelopes per device. Once full, enqueue returns HTTP 409
with `mailbox_full` until the recipient drains the mailbox. This counts
messages, not bytes. The relay imposes no separate pre-key batch limit.

Both client profiles require `max_response_bytes`, set to 8388608 (8 MiB)
for the entire decoded HTTP response, including any error body. A large drain
can exceed this limit after the server has removed the messages. The client
reports an uncertain outcome for oversized or malformed replies and timeouts.
Only a validated relay rejection with matching HTTP status supplies a public
error code. The client never automatically repeats a request.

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
and `--version` still work without it. Identity provisioning copies the
validated batch size into each generated profile.

| Profile | Logging | Client encryption mode |
| --- | --- | --- |
| `dev` | `DEBUG` | `PLAIN` reserved for synthetic test fixtures |
| `prod` | `INFO` | `ENCRYPTED` required |

Neither app currently needs a deployment credential. Keep private keys, messages
and session secrets out of configuration files and logs.

The [MessageEncryption interface](packages/protocol/src/nso_protocol/encryption.py)
has a [plain implementation](packages/protocol/src/nso_protocol/plain/) for local
tests with synthetic data. It passes bytes through unchanged, ignores context and
provides no confidentiality or authentication. The bundle generator produces
random placeholders, including a dummy signature. The caller supplies the batch
size and adds the user ID at registration. The wire contracts handle Base64.
The CLI rejects encrypted chat before connecting to the relay.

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
│ version        Show the client version.                                              │
│ chat           Start a local plain chat with synthetic data.                        │
│ init-identity  Create separate local identities for one or more users.               │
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

## Future tasks

- Consider separate pre-key and mailbox locks per device if unrelated users
  contend for the same queue lock. Keep the registry lock for registration
  and lookup. This would let Alice and Bob drain their mailboxes concurrently.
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
