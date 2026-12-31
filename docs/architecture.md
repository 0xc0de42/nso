# Architecture

## Boundaries and API

The client depends on the protocol and wire contracts; the relay depends only
on public wire contracts. Domain state is separate from HTTP and terminal I/O.
The only persistent lifecycle here is the lifetime of the three local processes.

All operations consuming server state use POST:

| Method and path | Purpose |
| --- | --- |
| POST /devices | Register public identity, signed prekey and batch of one-time prekeys |
| POST /devices/{user}/bundle | Return identity, signed prekey and at most one OPK; remove the OPK from the available queue |
| POST /messages | Queue an encrypted envelope for its recipient |
| POST /devices/{user}/inbox | Drain queued envelopes in FIFO order |

The relay serializes mutations under one lock, so two bundle requests cannot
claim the same OPK. It stores only public identity material, remaining public
prekeys, addressing metadata, ratchet headers and ciphertext/tag pairs.
The authenticated relay transport and account verification are out of scope.

## Registration and key agreement

Each device generates an X25519 agreement identity, an Ed25519 signing
identity, an X25519 signed prekey and a batch of X25519 OPKs (100 by default,
configurable for the demo). Both identity public halves are sent; the signing
key signs the raw signed prekey public bytes. All private material stays local.

For the first message to a peer, the initiator requests a bundle and checks
the prekey signature. It uses the recipient's public keys and a new X25519
ephemeral pair to perform the three X3DH exchanges, plus a fourth exchange if
an OPK was available. The recipient uses its corresponding private keys and
the initial message's public identity and ephemeral keys to compute the same
secret; the message names the signed prekey and optional OPK by identifier.

HKDF-SHA256 converts the concatenated DH outputs into a 32-byte shared key
with the X3DH domain-separation prefix and an application-specific label.
The absence of an OPK is the defined three-DH fallback, not an error.
The receiver discards its used OPK only after the initial message authenticates.

## Ratchet

We use the initialization described in the classic Double Ratchet specification:
the responder's signed prekey is its initial ratchet key, and the initiator
starts with a newly generated ratchet key and a sending chain. The responder
creates its receiving and sending chains when it authenticates the initial
message. The root key is updated through HKDF-SHA256 using a DH output and
the previous root key.

Each peer tracks an independent root, own/peer ratchet keys, send/receive
chain keys, message counters and previous sending-chain length. Every
message advances its sending chain using distinct HMAC-SHA256 inputs for the
message seed and successor chain key. The recipient advances the matching
receiving chain. On a new remote ratchet public key, the candidate state
derives the new receiving chain, generates a new local key, and derives the
next sending chain. A current ratchet public key is advertised in every
header; repeated sends in the same chain keep that ratchet public key but
always derive different message keys.

## Message authentication

HKDF-SHA256 expands each message seed into 80 bytes: a 32-byte AES key,
32-byte MAC key and 16-byte IV. Messages use AES-256-CBC with PKCS#7 padding
and encrypt-then-MAC (full HMAC-SHA256). The MAC covers a length-delimited
associated-data encoding (both identities plus the entire envelope context)
followed by the ciphertext. The MAC is checked in constant time before CBC
decryption. Invalid authentication, unexpected counters, invalid DH keys
and unknown prekeys fail instead of committing a state transition.
The receiver changes its ratchet and consumes its private OPK only after
successful authentication and UTF-8 decoding.

## Design choices and simplifications

- We use separate X25519 and Ed25519 identity keys instead of XEdDSA. The
  construction and wire format are educational and not WhatsApp-compatible.
- Signal's classic Double Ratchet initialization is used for the X3DH-to-ratchet
  composition. The initial message alone carries session setup metadata because
  the exercise assumes in-order, lossless delivery; WhatsApp repeats setup
  metadata until a response.
- A new DH key is created on a ratchet step, rather than per consecutive send;
  every individual message still gets new symmetric key material.
- The white paper describes 80-byte message material and the HMAC chain step;
  the HKDF expansion labels, wire encoding, padding and authenticated framing
  are specified locally (not claimed to match WhatsApp's private wire format).
- Each client stores a single session per peer. Concurrent first-contact attempts
  by both peers, account re-registration, rotation/replenishment, and resumption
  after a process restarts are out of scope.
- The client serializes foreground sends and background receives with one
  asynchronous lock. It fails closed for a peer when submission fails, rather
  than retry an uncertain send and risk message-key reuse.
