from __future__ import annotations

import hashlib

from homeassistant.components.device_tracker import SourceType, TrackerEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import DOMAIN, SIGNAL_UPDATE


def _events(pet):
    events = []
    for record in pet.get("records", []):
        if record.get("type") == "walk":
            events.extend(record.get("events", []))
    active = pet.get("active_walk") or {}
    events.extend(active.get("events", []))
    return [e for e in events if e.get("latitude") is not None and e.get("longitude") is not None]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities):
    pet_id = entry.data["pet_id"]
    pet = hass.data[DOMAIN]["pets"][pet_id]
    async_add_entities([
        PetEventTracker(pet_id, e) for e in _events(pet)
    ])
    known = set()

    @callback
    def add_missing():
        entities = []
        for event in _events(pet):
            event_id = f"{event.get('created_at', '')}_{event.get('type', '')}"
            if event_id in known:
                continue
            known.add(event_id)
            entities.append(PetEventTracker(pet_id, event))
        if entities:
            async_add_entities(entities)

    entry.async_on_unload(async_dispatcher_connect(
        hass, f"{SIGNAL_UPDATE}_{pet_id}", add_missing
    ))


class PetEventTracker(TrackerEntity):
    _attr_source_type = SourceType.GPS
    _attr_should_poll = False

    def __init__(self, pet_id, event):
        self.pet_id, self.event = pet_id, event
        stable = hashlib.sha256(
            f"{event.get('created_at')}_{event.get('type')}".encode()
        ).hexdigest()[:20]
        self._attr_unique_id = f"{pet_id}_event_{stable}"
        label = "Pipi" if event.get("type") == "pee" else "Selles"
        self._attr_name = f"{pet_id.title()} — {label} ({event.get('created_at', '')[:16]})"

    @property
    def latitude(self):
        return self.event.get("latitude")

    @property
    def longitude(self):
        return self.event.get("longitude")

    @property
    def extra_state_attributes(self):
        return {"pet_id": self.pet_id, "event_type": self.event.get("type"),
                "recorded_at": self.event.get("created_at"),
                "note": self.event.get("note", ""),
                "location_entity": self.event.get("location_entity"),
                "historical_marker": True}
