# NSO messaging

Run two Python clients against one Flask relay. Each client owns its identity,
pre-keys and conversation state. The encrypted demo sends public setup data,
routing information and authenticated ciphertext through the relay.

**Educational exercise.** Use test data. The clients trust the first public
keys they see. There is no independent identity verification or mailbox
authorization. The optional plain demo exposes messages to the relay.

[Encrypted demo](#encrypted-conversation) · [Protocol](#follow-an-encrypted-message)
· [Limitations](#known-gaps-and-limitations) · [Profiles](#profiles) · [Tests](#development)

## Build from a clean checkout

Install Python 3.12 and uv. From the root of a clean checkout of this revision,
run these commands in a Linux shell. The sync builds and installs all workspace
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

## Encrypted conversation

Start from the checkout root in each terminal. Use a fresh server. The default
relay address is `127.0.0.1:8000`. If this port is busy, change the port in
`apps/server/prod.toml` and the URL in `apps/client/prod.toml` together.

**Terminal 1** starts the relay.

```sh
uv run --locked --package nso-server nso-server --env prod
```

**Terminal 2** checks readiness and opens Alice's profile.

```sh
curl -fsS http://127.0.0.1:8000/health
client="$PWD/.venv/bin/nso-client"
(cd apps/client/.env.profiles/alice && "$client" --env prod chat)
```

**Terminal 3** opens Bob's profile.

```sh
client="$PWD/.venv/bin/nso-client"
(cd apps/client/.env.profiles/bob && "$client" --env prod chat)
```

Both clients should print `ENCRYPTED`. Enter commands at the `nso>` prompts
in row order. Each client must register the name in its own profile.

| Step | Alice | Bob | Expected response |
| --- | --- | --- | --- |
| 1 | `register alice` | | Alice receives a device UUID |
| 2 | | `register bob` | Bob receives a different UUID |
| 3 | `send bob hello` | | Queued with a message UUID |
| 4 | `send bob are you there?` | | Queued with another UUID |
| 5 | | `recv` | `alice: hello` then `alice: are you there?` |
| 6 | | `recv` | `Inbox empty` |
| 7 | | `send alice hi` | Queued |
| 8 | | `send alice yes` | Queued |
| 9 | `recv` | | `bob: hi` then `bob: yes` |
| 10 | `send bob great` | | Queued |
| 11 | | `recv` | `alice: great` |
| 12 | `quit` | `quit` | Both clients close their HTTP pools |

A receipt confirms queueing. Each `recv` removes all waiting envelopes. The
prompt treats quotes literally. Ctrl+C or EOF exits. Restart the relay and
both clients to repeat the demo with the same names. Reuse the identity
directories. Each new registration generates fresh pre-keys.

### Optional local plain conversation

Start a fresh server with `uv run --locked --package nso-server nso-server --env dev`.
In each of two other terminals run the following from the repository root
and use the same commands in the table.

```sh
uv run --locked --package nso-client nso-client --env dev chat
```

Only use synthetic messages. The [plain service](apps/client/src/nso_client/messaging.py)
uses placeholder public fields, caches a peer UUID after its first claim and
passes message bytes through unchanged. Bob makes his own claim to reply.
Plain clients log contents and accept only a local relay host (`127.0.0.1`,
`[::1]` or `localhost`). No identity files are required. Keep the plain and
encrypted demos on separate fresh relays.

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

### Follow an encrypted message

I built and tested plain delivery first so I could isolate HTTP and mailbox
errors before introducing session state. The main challenge in encryption
was keeping two clients synchronized when a server operation can succeed
before the caller knows its outcome. The [encrypted service](apps/client/src/nso_client/encrypted.py)
keeps one immutable session snapshot per peer. Protocol functions return
candidate updates. The service decides when each update becomes current.

```mermaid
sequenceDiagram
    participant A as Alice
    participant R as Relay
    participant B as Bob
    A->>R: Register public bundle
    B->>R: Register public bundle
    A->>R: Claim Bob's bundle once
    R-->>A: Public keys, signature and optional one-time key
    A->>A: Verify signature, establish sending chain
    A->>R: A1 and A2 with setup, ciphertext and tags
    B->>R: Drain Bob's queue
    R-->>B: A1 and A2
    B->>B: Derive matching keys, authenticate batch and prepare reply
    B->>R: B1 and B2 with new ratchet public key
    A->>R: Drain Alice's queue
    R-->>A: B1 and B2
    A->>A: Advance DH ratchet and verify both messages
    A->>R: A3 advertising Alice's next ratchet public key
    B->>R: Drain Bob's queue
    R-->>B: A3
```

1. **Registration.** [Device keys](packages/protocol/src/nso_protocol/encrypted/device.py)
   use separate X25519 agreement and Ed25519 signing identities in place of
   XEdDSA. Both public halves are published. The client signs the 32 raw
   bytes of its X25519 signed pre-key and retains the private half and an
   indexed batch of private one-time keys. The relay gets only the public
   projection. The signed pre-key has ID 1. Batch IDs start at 2.
2. **First contact.** [Agreement](packages/protocol/src/nso_protocol/encrypted/agreement.py)
   checks Bob's signature before Alice starts X3DH. The parties combine the
   ordered agreement results from [X3DH §3](https://signal.org/docs/specifications/x3dh/)
   including the optional fourth result when a one-time key is available.
   Bob uses the initial header to select his private keys. The relay has
   already removed the public one-time key when serving Alice's claim.
   Bob retires its private half only after successful batch authentication.
3. **Direction changes.** [Session](packages/protocol/src/nso_protocol/encrypted/session.py)
   passes the shared secret to the [ratchet](packages/protocol/src/nso_protocol/encrypted/ratchet.py).
   Bob's signed pre-key starts the responder ratchet. Alice's initial
   ratchet pair is separate from her X3DH ephemeral. Each message advertises
   the current sender ratchet public key. A1 and A2 share that public key
   and use distinct message keys. On a new peer key, the receiver derives
   a receiving chain, generates a new local pair and derives a sending chain
   for the next turn. B1 and A3 demonstrate this rotation. This follows the
   [Double Ratchet](https://signal.org/docs/specifications/doubleratchet/)
   interpretation of a fresh DH key per turn and a fresh symmetric key per message.
4. **Framing.** The client serializes a versioned [packet](packages/protocol/src/nso_protocol/encrypted/packet.py)
   inside the envelope payload. The header carries session and sender device
   IDs, the DH public key, the previous chain length and the message number.
   Until the first authenticated reply, Alice repeats her setup fields
   including identity keys, ephemeral public key and selected pre-key IDs.
   Bob reuses the existing session for subsequent messages. Replies need
   no second claim. Wire bytes use canonical Base64 in JSON.
5. **Authentication.** [Primitives](packages/protocol/src/nso_protocol/encrypted/primitives.py)
   use SHA-256 and distinct HKDF labels. The initial agreement uses the X25519
   domain prefix and a zero salt with `nso/v1/x3dh`. Each DH update uses the
   previous root as salt and `nso/v1/root` to derive the next root and chain.
   HMAC inputs `01` and `02` (hex) derive a message seed and next chain.
   `nso/v1/message` expands the seed with zero salt to a 32-byte AES key,
   32-byte MAC key and 16-byte IV. The client applies PKCS7 padding and
   AES-256-CBC, then authenticates length-framed context and ciphertext with
   HMAC-SHA256. Context binds the message UUID, both identities and addresses,
   version and full header. The receiver verifies the tag before decryption.
   The labels, canonical JSON framing and full tag are local conventions.

### Relay operations

| HTTP operation | Repository behavior |
| --- | --- |
| `POST /v1/devices` | [RegisterDevice](packages/contracts/src/nso_contracts/requests.py) carries the public identity and signing keys, a signed pre-key, its signature and a batch of one-time public keys. Registration assigns one device UUID per user. A duplicate leaves the original mailbox intact. |
| `POST /v1/bundles/<user_id>/claim` | Return the reusable public fields and consume one key. Because a claim changes state, it uses POST. Exhaustion leaves the directory entry available. |
| `POST /v1/messages` | Check the sender, recipient and destination device. Append the [envelope](packages/contracts/src/nso_contracts/shared.py) to the recipient's mailbox and echo the sender's message UUID. The receipt confirms queueing only. |
| `POST /v1/messages/<user_id>/drain` | Return all waiting envelopes in arrival order and clear the mailbox. One manual receive corresponds to one drain. |

### Failure handling

A validated receipt commits the proposed sending state. After a failed
enqueue, the client blocks that peer to avoid encrypting another message
with a spent key. A failed signature check creates no session. An invalid
drained batch releases no plaintext and commits no proposed ratchet or
private key changes. The affected conversations stop because the relay
already removed the batch. An uncertain registration or drain stops the
client's messaging operations. Restart all participants and the relay if
synchronization is lost. A failed claim can still consume a public pre-key.

### Why these boundaries

- **Client.** The [Typer entry point](apps/client/src/nso_client/main.py)
  loads validated settings. The [relay API](apps/client/src/nso_client/relay_api.py)
  reuses one HTTP connection pool per context. It checks the expected status,
  claimed user, enqueue receipt and every drained destination. A single wrong
  recipient or device invalidates the entire batch. Manual receiving fits synchronous HTTP and keeps
  command order explicit. Each service owns its registration
  and peer addresses for the lifetime of its HTTP pool. The [protocol](packages/protocol/src/nso_protocol/encrypted/session.py)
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
- **Trust.** Sessions pin the first identity and device seen for a peer during
  a run. A signature authenticates the pre-key under the supplied signing
  key. The demo has no independent verification of the owner. A malicious
  directory could substitute a complete identity on first contact.
- **Identity and delivery.** The relay checks addresses but has no mailbox
  authorization. Any caller can drain a user's queue, preventing delivery.
  An unrelated client lacks the established session keys. The relay sees
  public headers, addresses, approximate sizes and timing. Transport uses HTTP.
- **Protocol scope.** One device per user, one initiator per conversation,
  ordered delivery and no loss. Gaps, replays and conflicting initializations
  are rejected. There are no automatic retries, skipped keys, session recovery
  or multi-device support. The implementation uses the assigned parts of the
  WhatsApp overview v9 (25 February 2026) and local wire conventions. It has
  no interoperability claim. Python cannot guarantee private memory erasure.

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
use the configured log level. Message events are emitted at INFO.

The relay shares logging infrastructure but has no plaintext logging mode.
Never pass keys, credentials, session secrets or message bodies to ordinary
logger calls. Plain content logging is for synthetic debugging fixtures.
The prompt displays received text to the user. The messaging service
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
file explicitly sets `1000`. There is no code default.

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
Encrypted chat requires a seeded identity. Before connecting, the
[runtime factory](apps/client/src/nso_client/startup/messaging.py) loads the
selected key files, checks their types and creates the registration batch.
It never falls back to plain delivery.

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
│ chat           Start an interactive messaging session.                               │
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
uv run --locked --all-packages ruff check .
uv run --locked --all-packages ruff format --check .
uv run --locked --all-packages mypy
uv run --locked --all-packages pytest
```

Run `uv run --locked --all-packages pytest -q tests/e2e/test_cli_conversation.py`
for [real process scenarios](tests/e2e/test_cli_conversation.py) in both modes.
These include a five-client exchange and a third sender reaching a device
with an exhausted two-key batch. The tests observe HTTP payloads, claim counts
and log visibility. [Protocol tests](packages/protocol/tests/test_encrypted.py)
check state transitions, input rejection and independent derivation results.

## Future tasks

- Authenticate clients and authorize mailbox access before draining. Verify
  that anonymous requests and repeated attempts by Eve leave Bob's queue intact.
- Add independent identity fingerprint verification and a recovery workflow.

- Consider separate pre-key and mailbox locks per device if unrelated users
  contend for the same queue lock. Keep the registry lock for registration
  and lookup. This would let Alice and Bob drain their mailboxes concurrently.
- Add async HTTP support for automatic polling while the user types or sends
  messages, with coordinated session updates and clean task cancellation.
- Add WebSocket support for server-pushed message delivery. Keep these transport
  improvements optional. Synchronous HTTP with explicit receiving satisfies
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
