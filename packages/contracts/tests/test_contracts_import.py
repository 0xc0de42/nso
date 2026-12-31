"""Smoke test for the shared wire-contract package."""

import nso_contracts


def test_contracts_import() -> None:
    assert nso_contracts.__doc__
