from __future__ import annotations

import hashlib
from datetime import timedelta

from homeassistant.components.device_tracker import SourceType, TrackerEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util import dt as dt_util

from .const import DOMAIN, SIGNAL_UPDATE, pet_device_info

# Un marqueur 💧/💩 par besoin : on ne garde que les plus récents sur la carte
# pour ne pas accumuler des milliers d'entités. L'historique reste dans le journal.
MARKER_DAYS = 30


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


def _unique_id(pet_id, event):
    stable_source = event.get("id") or f"{event.get('created_at')}_{event.get('type')}"
    return f"{pet_id}_event_{hashlib.sha256(stable_source.encode()).hexdigest()[:20]}"


def _recent(events, now=None):
    """Besoins des MARKER_DAYS derniers jours (une date illisible est gardée)."""
    cutoff = (now or dt_util.utcnow()) - timedelta(days=MARKER_DAYS)
    recent = []
    for event in events:
        when = dt_util.parse_datetime(str(event.get("created_at") or ""))
        if when is not None and when.tzinfo is None:
            when = when.replace(tzinfo=dt_util.UTC)
        if when is None or when >= cutoff:
            recent.append(event)
    return recent


@callback
def _prune_markers(hass, entry, pet_id, keep_ids):
    """Retire du registre les marqueurs trop anciens de cet animal."""
    registry = er.async_get(hass)
    prefix = f"{pet_id}_event_"
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if (
            entity.domain == "device_tracker"
            and entity.unique_id.startswith(prefix)
            and entity.unique_id not in keep_ids
        ):
            registry.async_remove(entity.entity_id)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities):
    pet_id = entry.data["pet_id"]
    pet = hass.data[DOMAIN]["pets"][pet_id]
    initial_events = _recent(_events(pet))
    known = {_event_id(event) for event in initial_events}
    _prune_markers(hass, entry, pet_id, {_unique_id(pet_id, e) for e in initial_events})
    async_add_entities([PetEventTracker(pet_id, event, entry.data) for event in initial_events])

    @callback
    def add_missing():
        recent = _recent(_events(pet))
        new_entities = []
        for event in recent:
            event_id = _event_id(event)
            if event_id in known:
                continue
            known.add(event_id)
            new_entities.append(PetEventTracker(pet_id, event, entry.data))
        if new_entities:
            async_add_entities(new_entities)
        _prune_markers(hass, entry, pet_id, {_unique_id(pet_id, e) for e in recent})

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
        self._attr_unique_id = _unique_id(pet_id, event)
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
