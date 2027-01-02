# Relay JSON contracts

The Flask relay validates registration and enqueue bodies and stores public
bundles and queued envelopes in memory. Each device has a bounded mailbox.
A full mailbox rejects a new envelope without evicting any queued messages.

User IDs are case-sensitive and contain one or more ASCII letters, digits,
underscores or hyphens. A user ID identifies one device. These identifiers
provide routing only. They do not authenticate a sender or mailbox owner.

Pass raw bytes to Python constructors. JSON uses canonical standard Base64
with padding. Use `model_dump(mode="json")` for a JSON-compatible dictionary
and `model_validate_json(...)` to parse a JSON document. Extra fields are invalid.

## Registration and bundle claims

`POST /v1/devices` takes a `RegisterDevice` body. This example uses synthetic
32-byte public keys and a synthetic 64-byte signature. Key IDs are positive
integers. The initial batch contains at least one key with distinct IDs across
the batch. The client also advertises `max_response_bytes` as an integer
of at least 1024. Omitting it selects 8388608 bytes. The relay keeps this
limit with the mailbox and excludes it from public bundle claims.

```json
{
  "user_id": "alice",
  "max_response_bytes": 8388608,
  "identity_key": "SUlJSUlJSUlJSUlJSUlJSUlJSUlJSUlJSUlJSUlJSUk=",
  "signing_key": "U1NTU1NTU1NTU1NTU1NTU1NTU1NTU1NTU1NTU1NTU1M=",
  "signed_pre_key": {
    "key_id": 1,
    "public_key": "UFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFA=",
    "signature": "WFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWA=="
  },
  "one_time_pre_keys": [
    {"key_id": 2, "public_key": "T09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT08="}
  ]
}
```

The 201 receipt carries the server-assigned device ID.

```json
{"status":"registered","device_id":"00000000-0000-0000-0000-000000000001"}
```

`POST /v1/bundles/alice/claim` takes no body. Its 200 response includes
`device_id`, `user_id`, both identity and signing keys, the signed pre-key
and a single `one_time_pre_key`. The last field must be present even when the
batch is exhausted, in which case its value is `null`.

## Sending and draining

`POST /v1/messages` takes a `MessageEnvelope`. The sender supplies the message
UUID and the recipient's device UUID from the bundle. The nonempty `payload`
below decodes to the synthetic text `hello`. Base64 provides no confidentiality.
Only explicit local `dev` runs in `PLAIN` mode may use synthetic plaintext.
Encrypted clients put the serialized [client packet](../protocol/src/nso_protocol/encrypted/packet.py)
in the same field. The relay forwards these bytes without interpreting the
header, ciphertext or tag. The authenticated sender device ID in the header
gives the recipient an address for replies without another bundle claim.

```json
{
  "message_id": "00000000-0000-0000-0000-000000000003",
  "sender_id": "bob",
  "recipient_id": "alice",
  "recipient_device_id": "00000000-0000-0000-0000-000000000001",
  "payload": "aGVsbG8="
}
```

The 202 receipt echoes the sender's message ID.

```json
{"status":"queued","message_id":"00000000-0000-0000-0000-000000000003"}
```

`POST /v1/messages/alice/drain` takes no body. Its 200 response contains
the oldest envelopes that fit in one compact JSON response, including the
outer object and separators. The relay retains the remainder in order.
Repeat the request until the response is `{"messages":[]}`. The relay
rejects any enqueue that would exceed the recipient's budget even in a
single-message response.

## Public errors

`ErrorResponse.from_code(...)` selects a fixed message and HTTP status.
Only the code and message appear in the body.

```json
{"code":"invalid_request","message":"Invalid request."}
```

| HTTP status | Codes |
| --- | --- |
| 400 | `invalid_request` |
| 404 | `unknown_user`, `unknown_device`, `route_not_found` |
| 405 | `method_not_allowed` |
| 409 | `duplicate_user`, `device_mismatch`, `mailbox_full` |
| 413 | `message_too_large` |
| 415 | `unsupported_media_type` |
