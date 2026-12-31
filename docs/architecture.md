# Architecture

## Boundaries

Client -> shared wire contracts + client-only protocol
Server -> shared wire contracts

The server must not depend on the protocol package. Private keys, plaintext,
and session secrets stay client-side. The relay will store public key bundles
and queue ciphertext envelopes in memory.

## Planned milestones

1. Define public wire contracts and explicit errors.
2. Implement key generation, signed pre-key verification, and session setup.
3. Implement symmetric chains and asymmetric ratcheting.
4. Implement in-memory key directory and ciphertext relay.
5. Connect CLI flows and verify authenticated bidirectional exchanges.

This document describes intended architecture, not completed functionality.
