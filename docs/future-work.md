# Future work

[Current limitations](../README.md#known-gaps-and-limitations) · [Architecture](architecture.md) · [Test flows](testing.md)

## First priorities

### Authorize mailbox access

Today, anyone who knows Bob's user ID can drain his queue. Even if they
cannot read his encrypted messages, Bob loses them. I would authenticate
the device and check mailbox ownership before the repository removes
anything. A test should queue a message for Bob, reject anonymous and
repeated requests from Eve, then let Bob receive it exactly once.

### Verify peer identities

A valid pre-key signature tells Alice that the supplied signing key signed
the pre-key. It cannot tell her whether that key belongs to Bob. I would
let both users compare fingerprints over an independent channel, remember
verified identities across restarts and require confirmation when a key
changes. A test should replace a previously verified bundle and check that
sending pauses until the user resolves the change.

### Recover from interrupted delivery

A lost enqueue response leaves the sender uncertain. A lost drain response
can discard a whole batch. I would first define how long the relay remembers
message IDs and when a recipient acknowledges delivery. Then I would test
interrupted requests and duplicate deliveries, checking that a message
appears once and that recovery never reuses a spent message key.

## If the deployment grows

| Need | Possible change | Constraint to preserve |
| --- | --- | --- |
| One-time keys run low | Rate-limit claims and let devices publish replacement batches. | Reject limited requests before consuming a key. Keep private halves on the device. |
| Unrelated mailboxes contend | Measure contention before introducing per-device locks. | Keep claims and drains atomic under concurrent calls. |
| Multiple relay processes or restarts | Store public bundles and envelopes in PostgreSQL. | Use transactions for claims and drains. Keep session state on clients. |
| Messages should arrive while the user types | Start with background polling. Consider WebSockets if push delivery is needed. | Serialize updates to each session and stop workers cleanly on exit. |
