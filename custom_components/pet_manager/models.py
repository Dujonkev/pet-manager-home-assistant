"""Runtime data structures for Pet Manager config entries."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE
from homeassistant.helpers.storage import Store


@dataclass
class PetRuntimeData:
    """In-memory state and synchronization primitives for a single pet profile."""

    entry: PetManagerConfigEntry
    store: Store[dict[str, Any]]
    records: list[dict[str, Any]]
    active_walk: dict[str, Any] | None = None
    photo_updated: datetime | None = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    track_unsub: CALLBACK_TYPE | None = None
    refresh_unsub: CALLBACK_TYPE | None = None
    dirty: bool = False

    def serialize(self) -> dict[str, Any]:
        """Return JSON-serializable storage payload."""
        return {
            "records": self.records,
            "active_walk": self.active_walk,
        }


type PetManagerConfigEntry = ConfigEntry[PetRuntimeData]
