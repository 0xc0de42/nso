"""Relay operations work without a Flask application or request context."""

from nso_server import relay


def test_health() -> None:
    assert relay.health() == {"status": "ok"}


def test_claim_matches_registered_device() -> None:
    receipt = relay.register_device()
    bundle = relay.claim_bundle("alice")
    assert bundle.user_id == "alice"
    assert bundle.device_id == receipt.device_id
    assert bundle.one_time_pre_key is not None
    assert relay.claim_bundle("alice") == bundle


def test_stub_does_not_persist_messages() -> None:
    assert relay.enqueue_message().status == "queued"
    assert relay.drain_messages("bob").messages == ()
