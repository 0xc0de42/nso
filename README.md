# NSO messaging

Run two Python clients against one Flask relay. Each client owns its identity,
pre-keys and conversation state. The encrypted demo sends public setup data,
routing information and authenticated ciphertext through the relay.

**Educational exercise.** Use test data. The clients trust the first public
keys they see. There is no independent identity verification or mailbox
authorization. Both profiles encrypt every message and log only metadata.

[Quick start](#quick-start) · [Design](#process-and-design) · [Limitations](#known-gaps-and-limitations) · [Documentation](#documentation)

## Quick start

Use Python 3.12, uv, curl and a Linux shell. Open three terminals at the repository
root. In the first terminal, install the locked workspace and create Alice
and Bob once. On an existing checkout, preserve your local `.env` files and
check the [required settings](docs/configuration.md#client-identities).

```sh
uv sync --locked --all-packages
cp apps/client/.env.example apps/client/.env
cp apps/server/.env.example apps/server/.env
uv run --locked --package nso-client nso-client --env prod init-identity alice bob
```

The two profiles under `apps/client/.env.profiles/` contain **unencrypted
private keys**. Keep them local and out of archives. Each client runs from
its own profile directory. Both example files select `prod`. The commands
below select it explicitly so an inherited environment cannot change the demo.

### Start the relay and clients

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

If port 8000 is busy, [change the relay and client ports](docs/configuration.md#connection-settings-and-limits)
before starting the three processes.

### Exchange messages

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

A receipt confirms queueing. Each `recv` takes the oldest messages that fit
in one response. For a large backlog, repeat `recv` until you see `Inbox empty`.
The prompt treats quotes literally. Ctrl+C or EOF exits. Restart the relay and
both clients to repeat the demo with the same names. Reuse the identity
directories. Each new registration generates fresh pre-keys.

## Process and design

I first ran two clients with synthetic messages to check addresses, ordering
and one-time key consumption in isolation. Once delivery worked, I added
key agreement and the ratchet, then ran the same conversations through the
encrypted client. I removed the temporary plaintext path so the development
profile exercises the same protocol as the demo.

I used five messages in the demo because a single round trip only shows
that Alice can read Bob's reply. Sending twice in each direction and then
switching back also checks that consecutive messages advance one chain
and that Alice can start a new one.

```mermaid
flowchart LR
    A["Alice · CLI and local session"] <-->|"HTTP"| R["Relay · public bundles and mailboxes"]
    R <-->|"HTTP"| B["Bob · CLI and local session"]
```

The hardest part was deciding when state changes become permanent.
Claiming a one-time key and draining a mailbox each need to be atomic.
On the client, a timeout can leave a send in doubt. I keep the current
session immutable while preparing a message and commit the next state only
after a matching receipt. If enqueue fails, the client blocks that peer
to avoid reusing a message key, even on a definite rejection.

A second problem was the difference between queue capacity and response
size. In testing, 50 messages of 100,000 bytes each fit the queue, but the
encoded response exceeded the client's 8 MiB limit. The relay had already
cleared the queue. Each client now registers its response limit. The relay
accounts for JSON and Base64 overhead and leaves the rest queued.

To trace the demo in code, start with [send and receive](apps/client/src/nso_client/encrypted.py),
then follow [session setup and packet handling](packages/protocol/src/nso_protocol/encrypted/session.py)
and the [ratchet](packages/protocol/src/nso_protocol/encrypted/ratchet.py).
The [architecture guide](docs/architecture.md) walks through each turn.

## Known gaps and limitations

- **Manual delivery.** Each client waits for a `recv` command. There is no
  background polling. A client that exits loses its registration state.
- **Interrupted requests.** Once a batch leaves the relay, a lost response
  can still lose those messages. A failed authentication discards the batch
  and stops the conversations in it. Restart the relay and clients to recover
  from a stopped conversation.
- **Trust.** Sessions pin the first identity and device seen for a peer during
  a run. A signature authenticates the pre-key under the supplied signing
  key. The demo has no independent verification of the owner. A malicious
  directory could substitute a complete identity on first contact.
- **Identity and delivery.** The relay checks addresses but has no mailbox
  authorization. Any caller can drain a user's queue, preventing delivery.
  An unrelated client lacks the established session keys. The relay sees
  public headers, addresses, approximate sizes and timing. Transport uses HTTP.
- **Protocol choices.** I used separate X25519 agreement and Ed25519 signing
  keys in place of XEdDSA. Both public keys are published. Consecutive sends
  use a fresh message key each time and keep the same DH public key until
  the direction changes.
- **Protocol scope.** One device per user, one initiator per conversation,
  ordered delivery and no loss. Gaps, replays and conflicting initializations
  are rejected. There are no automatic retries, skipped keys, session recovery
  or multi-device support. The implementation uses the assigned parts of the
  WhatsApp overview v9 (25 February 2026) and local wire conventions. It has
  no interoperability claim. Python cannot guarantee private memory erasure.
- **Lifetime.** The directory and queues disappear with the repository.
  Separate server processes cannot share this memory. Durable storage and
  pre-key replenishment are outside the exercise.

With more time, I would prioritize mailbox authorization and independent
identity verification. See [future work](docs/future-work.md) for the tradeoffs.

## Run the tests

```sh
uv run --locked --all-packages pytest
```

## Documentation

| Guide | What it covers |
| --- | --- |
| [Architecture and protocol](docs/architecture.md) | Sequence diagram, key lifetimes, X3DH, Double Ratchet and failure handling |
| [Configuration and logging](docs/configuration.md) | Profiles, identity files, connection limits and log visibility |
| [End-to-end tests](docs/testing.md) | Individual scenarios, process isolation, wire checks and development commands |
| [Future work](docs/future-work.md) | Priorities, tradeoffs and ways to verify improvements |
| [Relay JSON contracts](packages/contracts/README.md) | Request and response examples, encoding and errors |
| [HTTP adapter](packages/http/README.md) | Transport behavior and failure reporting |

## References

- [Signal X3DH specification](https://signal.org/docs/specifications/x3dh/)
- [Signal Double Ratchet specification](https://signal.org/docs/specifications/doubleratchet/)
- [WhatsApp encryption overview](https://www.whatsapp.com/security/WhatsApp-Security-Whitepaper.pdf)

Original educational work. No affiliation with Signal or WhatsApp. Do not use
this implementation to protect real communications.
