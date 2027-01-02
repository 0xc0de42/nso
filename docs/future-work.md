# Future work

[Current limitations](../README.md#known-gaps-and-limitations) · [Architecture](architecture.md) · [Test flows](testing.md)

## First priorities

### Authorize mailbox access

Today, anyone who knows Bob's user ID can drain his queue. Even if they
cannot read his encrypted messages, Bob loses them. I would authenticate
the device and check mailbox ownership before the repository removes
anything.

Queue two messages for Bob, reject anonymous requests and repeated attempts
by Eve, then check that Bob receives both messages once and in order.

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

## Logging and observability

### Monitor the relay without collecting message content

The [shared logger](../packages/logging/src/nso_logging/__init__.py) already
writes structured events to stderr. Request events include the registered
endpoint and HTTP status. These can show how often requests fail. To see
which operations are slow, add request duration and track latency by endpoint.

I would start with a dashboard for request volume, error rates and latency.
Track mailbox capacity rejections and claims served without a one-time key
separately. A claim can succeed with an exhausted batch, so HTTP status
alone misses that condition.

Export only approved metadata. Keep user, device and message IDs out of
metric labels. Exclude raw URLs, payloads, keys and session secrets from
telemetry. The [plain client logs](configuration.md#logging) can contain
synthetic message text and should stay local. Extend the [end-to-end
checks](testing.md#what-the-tests-observe) to inspect exported events for
the synthetic marker and confirm delivery still works with the collector offline.

## Message delivery

### Add async HTTP polling

Today the client waits for `recv`. An optional background task could poll
the relay through an asynchronous [HTTP adapter](../packages/http/README.md)
while the user types or sends. Keep one drain in flight per client and
coordinate sends with the [batch update](architecture.md#when-state-changes)
so a receive cannot overwrite a newer session. On exit, stop polling and
finish handling any in-flight drain before closing the connection pool.

Test a reply arriving while the user types, a send during a drain and
shutdown with a pending request. An uncertain drain must still stop the
client because the relay may have removed the batch.

### Support WebSocket notifications

If idle polling creates too much traffic, the relay could push a mailbox
notification over an authenticated WebSocket. The client would still drain
the queue over HTTP. This keeps one delivery path for manual and automatic
receives. Check the queue on reconnect to catch missed notifications and
test that duplicate notifications never display a message twice.

## Pre-key availability

### Rate-limit bundle claims

Limit claims by both requester and target device. Check the limits before
removing a one-time public key. Test that repeated requests from one caller
cannot exhaust Bob's batch and that a rejected request leaves the next key
available to another authorized caller.

### Replenish one-time pre-keys

The client currently generates a fixed batch at startup. When the remaining
public key count drops below a threshold, the device could generate another
batch and upload only the public halves. Use distinct IDs across batches
and retain private keys needed by messages still in transit. Test delivery
of a delayed initial message after replenishment. Measure consumption before
considering adaptive batch sizes.

## Relay storage and concurrency

### Reduce contention between devices

The [in-memory repository](../apps/server/src/nso_server/repository/memory.py)
shares one lock across all pre-key queues and another across all mailboxes.
Measure wait times under concurrent traffic. If unrelated devices block
each other, keep the registry lock for registration and lookup and give
each device its own pre-key and mailbox locks. Verify Alice and Bob can
drain concurrently while competing claims for Bob's last key still yield
exactly one winner.

### Persist public bundles and queues in PostgreSQL

A PostgreSQL implementation of the [repository interface](../apps/server/src/nso_server/repository/interface.py)
would let multiple relay processes share state across restarts. Use
transactions for claims and ordered drains. Run the [repository tests](../apps/server/tests/test_repository.py)
against two independent database connections and verify that a restart
preserves queued envelopes without restoring consumed keys. Private keys
and session state stay on the clients.

## Longer-term extensions

These features go beyond the current one-to-one text conversation.

- **Multiple devices.** Give each device its own registration, mailbox and
  sessions. Define how a user links or revokes a device and test that a
  revoked device receives no new messages.
- **Group conversations.** Define membership changes and who can read each
  message. Test joins and departures before supporting larger groups.
- **Attachments.** Encrypt files on the sender's device and keep the file
  key inside the encrypted conversation. Define size limits and expiry,
  then test interrupted transfers and cleanup of abandoned uploads.
