# Threat model

This is an educational prototype, not audited or production-ready.

## Planned security goals

- Keep plaintext and key material off the relay.
- Authenticate signed pre-keys before establishing sessions.
- Derive distinct message keys and authenticate received messages.
- Advance session state consistently and reject invalid input.

## Known limitations and non-goals

The initial scaffold has no cryptographic implementation. The eventual
prototype assumes in-order delivery and focuses on a single device per user.
Persistent state, group messaging, authenticated transport, identity
verification UX, and production operational protections are outside the
initial scope. A malicious relay could substitute identity material unless
peers have a separate trust mechanism; do not claim production-grade security.
