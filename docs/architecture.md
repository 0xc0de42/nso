# Architecture and protocol

[Quick start](../README.md#quick-start) · [Test flows](testing.md) · [Wire examples](../packages/contracts/README.md)

Each client runs in its own process. The relay owns a public key directory
and a queue per registered device. It can route an envelope using the outer
JSON fields without parsing the encrypted packet inside.

## Where state lives

| State | Owner | Lifetime |
| --- | --- | --- |
| Agreement and signing identities | Client profile on disk | Reused across runs |
| Signed and one-time private pre-keys | Client process | Generated at encrypted chat startup. A used one-time key leaves the active set after a successful receive. |
| Public bundle and remaining public pre-keys | Relay repository | Registration until relay exit, with at most one public one-time key removed per claim |
| Session and directional chains | Client process, one session per peer | First contact until client exit |
| Queued envelopes | Recipient mailbox on the relay | Enqueue until drain or relay exit |

## Follow an encrypted message

The labels below correspond to the five sends in the [demo](../README.md#exchange-messages).
A1 and A2 are Alice's first two messages, B1 and B2 are Bob's replies,
and A3 is Alice's next turn.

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

1. **Registration.** [Device keys](../packages/protocol/src/nso_protocol/encrypted/device.py)
   use separate X25519 agreement and Ed25519 signing identities in place of
   XEdDSA. Both public halves are published. The client signs the 32 raw
   bytes of its X25519 signed pre-key and retains the private half and an
   indexed batch of private one-time keys. The relay gets only the public
   projection. The signed pre-key has ID 1. Batch IDs start at 2.
2. **First contact.** [Agreement](../packages/protocol/src/nso_protocol/encrypted/agreement.py)
   checks Bob's signature before Alice starts X3DH. The parties combine the
   ordered agreement results from [X3DH §3](https://signal.org/docs/specifications/x3dh/)
   including the optional fourth result when a one-time key is available.
   Bob uses the initial header to select his private keys. The relay has
   already removed the public one-time key when serving Alice's claim.
   Bob retires its private half only after successful batch authentication.
3. **Direction changes.** [Session](../packages/protocol/src/nso_protocol/encrypted/session.py)
   passes the shared secret to the [ratchet](../packages/protocol/src/nso_protocol/encrypted/ratchet.py).
   Bob's signed pre-key starts the responder ratchet. Alice's initial
   ratchet pair is separate from her X3DH ephemeral. Each message advertises
   the current sender ratchet public key. A1 and A2 share that public key
   and use distinct message keys. On a new peer key, the receiver derives
   a receiving chain, generates a new local pair and derives a sending chain
   for the next turn. B1 and A3 demonstrate this rotation. This follows the
   [Double Ratchet](https://signal.org/docs/specifications/doubleratchet/)
   interpretation of a fresh DH key per turn and a fresh symmetric key per message.
4. **Framing.** The client serializes a versioned [packet](../packages/protocol/src/nso_protocol/encrypted/packet.py)
   inside the envelope payload. The header carries session and sender device
   IDs, the DH public key, the previous chain length and the message number.
   Until the first authenticated reply, Alice repeats her setup fields
   including identity keys, ephemeral public key and selected pre-key IDs.
   Bob reuses the existing session for subsequent messages. Replies need
   no second claim. Wire bytes use canonical Base64 in JSON.
5. **Authentication.** [Primitives](../packages/protocol/src/nso_protocol/encrypted/primitives.py)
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

## When state changes

The [encrypted service](../apps/client/src/nso_client/encrypted.py) owns the current
device keys and session map. Protocol functions propose replacements.

| Operation | When the client commits | What happens on failure |
| --- | --- | --- |
| Register | The relay returns a validated device UUID. | An uncertain outcome stops messaging for this client. |
| Claim | The client verifies the signed pre-key before starting a session. | No session is saved. The relay may already have consumed a one-time public key. |
| Send | The receipt matches the queued message UUID. | Once the message has been sealed, any enqueue failure blocks that peer to prevent key reuse. |
| Receive | Every envelope in the drained batch authenticates. | A failed authentication discards all proposed changes and plaintext and blocks every peer in the batch. An uncertain drain stops the client. |

For example, if the last message in a batch fails authentication, the CLI
displays none of the earlier messages. The relay already removed the batch,
so rolling back the client cannot restore delivery. Restart the relay and
clients together to start fresh.

## Relay operations

| HTTP operation | Repository behavior |
| --- | --- |
| `POST /v1/devices` | [RegisterDevice](../packages/contracts/src/nso_contracts/requests.py) carries the public identity and signing keys, a signed pre-key, its signature, a batch of one-time public keys and the client's response limit. Registration assigns one device UUID per user. A duplicate leaves the original mailbox intact. |
| `POST /v1/bundles/<user_id>/claim` | Return the reusable public fields and consume one key. Because a claim changes state, it uses POST. Exhaustion leaves the directory entry available. |
| `POST /v1/messages` | Check the sender, recipient and destination device. Append the [envelope](../packages/contracts/src/nso_contracts/shared.py) to the recipient's mailbox and echo the sender's message UUID. The receipt confirms queueing only. |
| `POST /v1/messages/<user_id>/drain` | Atomically remove the largest FIFO batch that fits the recipient's response limit. Each manual receive takes one batch. |

## Why these boundaries

- **Client.** The [Typer entry point](../apps/client/src/nso_client/main.py)
  loads validated settings. The [relay API](../apps/client/src/nso_client/relay_api.py)
  reuses one HTTP connection pool per context. It checks the expected status,
  claimed user, enqueue receipt and every drained destination. A single wrong
  recipient or device invalidates the entire batch. Manual receiving keeps command order explicit.
  Each service owns its registration
  and peer addresses for the lifetime of its HTTP pool. The [protocol](../packages/protocol/src/nso_protocol/encrypted/session.py)
  belongs on the client so the relay never needs private keys or session secrets.
- **Server.** [Flask routes](../apps/server/src/nso_server/routes.py) handle HTTP
  status codes, input validation and serialization. The [relay service](../apps/server/src/nso_server/relay.py)
  converts repository results into public responses and logs successful
  operations using only event names, message IDs and counts. The [app factory](../apps/server/src/nso_server/main.py)
  receives a repository and logger. Each server run has its own in-memory state.
- **Storage.** The [in-memory adapter](../apps/server/src/nso_server/repository/memory.py)
  keeps reusable public fields frozen. A deque lets each claim remove the
  first key efficiently. A second deque holds envelopes and their encoded
  sizes. At enqueue the relay measures each immutable envelope once, outside
  the mailbox lock. It rejects an envelope that would exceed the registered
  limit by itself. Under the lock a drain subtracts the wrapper, envelope
  sizes and separators from the budget and removes only whole messages.
  The route uses the same compact JSON serialization as the size calculation.
  Each repository has three locks. One protects
  the device registry, one protects all pre-key queues and one protects all
  mailboxes. Registrations never replace or remove a device, so operations
  release the registry lock before taking a queue lock. A claim can proceed
  during a drain, even for the same user.
- **Transport.** The HTTP adapter makes one attempt. A timeout can occur
  after a claim, enqueue or drain has succeeded. An automatic retry could
  consume another key or duplicate a message. A lost drain response can lose
  the batch even though the server handled the request correctly.

## References

- [Signal X3DH specification](https://signal.org/docs/specifications/x3dh/)
- [Signal Double Ratchet specification](https://signal.org/docs/specifications/doubleratchet/)
- [WhatsApp encryption overview](https://www.whatsapp.com/security/WhatsApp-Security-Whitepaper.pdf)
