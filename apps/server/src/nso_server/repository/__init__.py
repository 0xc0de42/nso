"""Relay storage interface and adapters."""

from nso_server.repository.interface import RelayRepository
from nso_server.repository.memory import InMemoryRelayRepository

__all__ = ["InMemoryRelayRepository", "RelayRepository"]
