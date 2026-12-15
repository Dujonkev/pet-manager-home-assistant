"""Diagnostics Pet Manager (notes, photos et positions GPS masquées)."""

from __future__ import annotations

from collections import Counter
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN

TO_REDACT = {
    "photo",
    "latitude",
    "longitude",
    "note",
    "description",
    "title",
    "track",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Résumé de l'animal et de son journal, sans contenu personnel."""
    pet = hass.data.get(DOMAIN, {}).get("pets", {}).get(entry.data["pet_id"], {})
    records = pet.get("records", [])
    walk = pet.get("active_walk")
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "records": {
            "total": len(records),
            "by_type": dict(Counter(r.get("type", "inconnu") for r in records)),
            "missing_id": sum(1 for r in records if "id" not in r),
            "pending_reminders": sum(
                1 for r in records
                if r.get("type") == "health_event" and r.get("due_date") and not r.get("reminder_sent")
            ),
            "last": async_redact_data(records[-5:], TO_REDACT),
        },
        "active_walk": async_redact_data(walk, TO_REDACT) if walk else None,
    }
