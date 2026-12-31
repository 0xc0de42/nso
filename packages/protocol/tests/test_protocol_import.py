"""Smoke test for the client-side protocol package."""

import nso_protocol


def test_protocol_import() -> None:
    assert nso_protocol.__doc__
