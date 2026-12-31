# nso

A minimal educational end-to-end encrypted messenger written in Python. Two
independent terminal clients establish a session and exchange encrypted messages
through an in-memory HTTP relay. This is **not audited or production-ready**.

## Run a conversation

Install Python 3.12 and [uv](https://docs.astral.sh/uv/), then from a clean checkout:

```sh
uv sync --all-packages --locked
```

Start the following three terminals in the repository root:

```sh
# Terminal 1 — relay
uv run --no-sync nso-server
```

```sh
# Terminal 2 — Alice
uv run --no-sync nso-client chat --user alice --peer bob
```

```sh
# Terminal 3 — Bob
uv run --no-sync nso-client chat --user bob --peer alice
```

Wait for both clients to report registration. Type `hello Bob` in Alice's terminal;
Bob will receive it automatically. Type `hello Alice` in Bob's terminal, and
send another message from Alice to exercise a second DH ratchet. Both can send
several consecutive messages. Use `/quit` to exit.

| Command | Purpose |
| --- | --- |
| `/chat USER` | Select another recipient |
| `/status` | Show session status, chain counters, and ratchet steps |
| `/recv` | Poll manually (automatic polling runs every 0.5 seconds) |
| `/help` | Show commands |
| `/quit` | Exit the client |

Identity keys and sessions live for the lifetime of a client process. After
exiting, restart the relay and both clients to reuse the same usernames. The
relay rejects duplicate registrations rather than overwrite a device identity.

## Architecture

```text
Alice (CLI)  --- public bundles / ciphertext --->  HTTP relay
    |                                                  |
    +---- X3DH + Double Ratchet (local only)            |
                                          Bob (CLI) <--+
```

| Component | Responsibility |
| --- | --- |
| `apps/client` | Terminal, HTTP transport adapter, device and session orchestration |
| `apps/server` | Public key directory, atomic prekey allocation, FIFO ciphertext queues |
| `packages/contracts` | Immutable, validated public wire DTOs |
| `packages/protocol` | Client-side key generation, X3DH, KDF chains, DH ratchet and authentication |

The relay has no dependency on the protocol package and never receives private
keys, session secrets or message plaintext from a conforming client.
See [architecture](docs/architecture.md) and [threat model](docs/threat-model.md)
for the exact protocol flow and limitations.

## Development and verification

```sh
uv sync --all-packages --locked
uv run --locked --all-packages ruff check .
uv run --locked --all-packages ruff format --check .
uv run --locked --all-packages mypy
uv run --locked --all-packages pytest
```

The suite checks public wire validation, X3DH with and without a one-time
prekey, signature rejection, independent message chains, direction changes,
atomic prekey consumption, FIFO delivery, and rejection of modified or replayed
envelopes without committing invalid session state. The end-to-end tests use
the real HTTP adapter against the relay and also exercise two separate CLI
processes over loopback HTTP. The GitHub Actions workflow runs these suites
through the existing component and integration validation jobs.

## Process and decisions

The implementation starts from the X3DH and Double Ratchet specifications,
keeps crypto state transitions isolated from I/O, and then composes a
thin HTTP relay and CLI. The hardest correctness detail is the boundary
between a candidate receiving state and an authenticated message: failed
authentication must not advance the chain or consume a private one-time prekey.
Tests cover this explicitly.

The main deliberate choices are a single process per user, one device per
user, in-memory storage, immutable ratchet values, validated wire data, and
a small transport port. The protocol does not use a prebuilt Signal session
or ratchet implementation.

## References

- [Signal X3DH specification](https://signal.org/docs/specifications/x3dh/)
- [Signal Double Ratchet specification, Sections 2–3](https://signal.org/docs/specifications/doubleratchet/)
- [WhatsApp Encryption Overview, 25 February 2026, pages 3–5 and 13–16](https://www.whatsapp.com/security/WhatsApp-Security-Whitepaper.pdf)

Original educational work. No affiliation with Signal or WhatsApp.
Do not use this application to protect actual communications.
