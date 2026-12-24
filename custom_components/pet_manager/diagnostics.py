"""Diagnostics for Pet Manager (notes, photos, and GPS coordinates redacted)."""

from __future__ import annotations

from collections import Counter
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .models import PetManagerConfigEntry

TO_REDACT = {
    "photo",
    "latitude",
    "longitude",
    "note",
    "description",
    "title",
    "track",
    "pet_track",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: PetManagerConfigEntry
) -> dict[str, Any]:
    """Return a privacy-safe diagnostic summary of a pet profile."""
    pet = entry.runtime_data
    records = pet.records
    walk = pet.active_walk
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "records": {
            "total": len(records),
            "by_type": dict(Counter(r.get("type", "unknown") for r in records)),
            "missing_id": sum(1 for r in records if "id" not in r),
            "pending_reminders": sum(
                1
                for r in records
                if r.get("type") == "health_event"
                and r.get("due_date")
                and not r.get("reminder_sent")
                and not r.get("completed")
            ),
            "last": async_redact_data(records[-5:], TO_REDACT),
        },
        "active_walk": async_redact_data(walk, TO_REDACT) if walk else None,
    }
