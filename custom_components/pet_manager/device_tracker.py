from __future__ import annotations

import hashlib

from homeassistant.components.device_tracker import SourceType, TrackerEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import DOMAIN, SIGNAL_UPDATE, pet_device_info


def _events(pet):
    events = []
    for record in pet.get("records", []):
        if record.get("type") == "walk":
            events.extend(record.get("events", []))
    active = pet.get("active_walk") or {}
    events.extend(active.get("events", []))
    return [
        event for event in events
        if event.get("latitude") is not None and event.get("longitude") is not None
    ]


def _event_id(event):
    return event.get("id") or f"{event.get('created_at', '')}_{event.get('type', '')}"


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities):
    pet_id = entry.data["pet_id"]
    pet = hass.data[DOMAIN]["pets"][pet_id]
    initial_events = _events(pet)
    known = {_event_id(event) for event in initial_events}
    async_add_entities([PetEventTracker(pet_id, event, entry.data) for event in initial_events])

    @callback
    def add_missing():
        new_entities = []
        for event in _events(pet):
            event_id = _event_id(event)
            if event_id in known:
                continue
            known.add(event_id)
            new_entities.append(PetEventTracker(pet_id, event, entry.data))
        if new_entities:
            async_add_entities(new_entities)

    entry.async_on_unload(async_dispatcher_connect(
        hass, f"{SIGNAL_UPDATE}_{pet_id}", add_missing
    ))


class PetEventTracker(TrackerEntity):
    _attr_source_type = SourceType.GPS
    _attr_should_poll = False

    def __init__(self, pet_id, event, entry_data=None):
        self.pet_id, self.event = pet_id, event
        if entry_data:
            self._attr_device_info = pet_device_info(entry_data)
        stable_source = event.get("id") or f"{event.get('created_at')}_{event.get('type')}"
        stable = hashlib.sha256(stable_source.encode()).hexdigest()[:20]
        self._attr_unique_id = f"{pet_id}_event_{stable}"
        is_pee = event.get("type") == "pee"
        label = "Pipi" if is_pee else "Selles"
        timestamp = event.get("created_at", "")[:16]
        self._attr_name = f"{pet_id.title()} — {label} ({timestamp})"
        # Emoji affiché sur la carte : 💧 pour pipi, 💩 pour caca.
        self._attr_entity_picture = f"/pet_manager/markers/{'pee' if is_pee else 'poop'}.svg"
        self._attr_icon = "mdi:water" if is_pee else "mdi:emoticon-poop"

    @property
    def latitude(self):
        return self.event.get("latitude")

    @property
    def longitude(self):
        return self.event.get("longitude")

    @property
    def extra_state_attributes(self):
        return {
            "pet_id": self.pet_id,
            "event_type": self.event.get("type"),
            "recorded_at": self.event.get("created_at"),
            "note": self.event.get("note", ""),
            "location_entity": self.event.get("location_entity"),
            "historical_marker": True,
        }
