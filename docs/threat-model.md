# Threat model and known limitations

## Security behavior tested

- A conforming client does not send plaintext, private keys, root keys, chain
  keys or message keys to the relay.
- The initiator verifies the returned signed prekey before deriving the secret.
- Server-side one-time prekeys are allocated atomically; a private OPK is
  retained until the matching initial ciphertext authenticates.
- Each message derives independent AES/MAC/IV material from its directional
  chain. The root and chains evolve on a DH ratchet step.
- The MAC binds ciphertext, addressing metadata, identities and ratchet/setup
  headers. Invalid messages do not advance receive state; replayed or unexpected
  in-order counters are rejected. Authentication is checked before CBC unpadding.
- Private key objects and key bytes are excluded from domain model
  representations; neither application logs cryptographic secrets.

## Limits

This is an educational demonstration, not an audited cryptographic system.

- Public key discovery is not independently authenticated. A malicious relay
  can substitute identity bundles; the signed prekey check validates the key
  relative to the returned signing identity, not the real person.
- There is no account or device authentication, TLS/Noise, access token or
  authorization for the public relay API. The relay is intended for loopback
  development, not deployment. It can observe metadata and deny or reorder
  delivery; malicious input can consume prekeys or drain queues.
- In-order, lossless delivery is assumed. No retransmission, skipped-message
  keys, duplicate initial session resolution, prekey rotation/replenishment or
  durable replay protection. A submission error stops the affected session;
  process restart requires fresh registration and a fresh relay or username.
- One device per user, no groups, media, multi-device linking or persistent
  keys/queues. A process compromise exposes whatever key material is present.
- Python cannot guarantee physical memory zeroization. Releasing references
  to used message keys and prekeys is a logical state transition, not proof
  that the bytes have disappeared from memory.
- Cryptographic primitives are taken from libraries, but protocol composition,
  wire format and state machine are specific to this project and have not been
  externally reviewed or tested against a Signal or WhatsApp implementation.

A production version needs an established audited protocol implementation,
authenticated identity verification and transport, persistent state protection,
explicit recovery semantics, quotas and broader adversarial testing.
