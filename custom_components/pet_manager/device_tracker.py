"""Device tracker platform creating GPS potty markers for recent walks."""

from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
from typing import Any

from homeassistant.components.device_tracker import SourceType, TrackerEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import SIGNAL_UPDATE, pet_device_info
from .helpers import normalize_utc, parse_datetime_utc
from .models import PetManagerConfigEntry, PetRuntimeData

PARALLEL_UPDATES = 0

# Keep only recent potty markers on the map so entity counts stay bounded.
MARKER_DAYS = 30


def _events(pet: PetRuntimeData | dict[str, Any]) -> list[dict[str, Any]]:
    records = pet.records if isinstance(pet, PetRuntimeData) else pet.get("records", [])
    active = (pet.active_walk if isinstance(pet, PetRuntimeData) else pet.get("active_walk")) or {}
    events: list[dict[str, Any]] = []
    for record in records:
        if record.get("type") == "walk":
            events.extend(record.get("events", []))
    events.extend(active.get("events", []))
    return [
        event
        for event in events
        if event.get("latitude") is not None and event.get("longitude") is not None
    ]


def _event_id(event: dict[str, Any]) -> str:
    return event.get("id") or f"{event.get('created_at', '')}_{event.get('type', '')}"


def _unique_id(pet_id: str, event: dict[str, Any]) -> str:
    stable_source = event.get("id") or f"{event.get('created_at')}_{event.get('type')}"
    return f"{pet_id}_event_{hashlib.sha256(stable_source.encode()).hexdigest()[:20]}"


def _recent(events: list[dict[str, Any]], now: datetime | None = None) -> list[dict[str, Any]]:
    """Keep potty events within MARKER_DAYS (unparseable timestamps are retained)."""
    ref = normalize_utc(now) if now is not None else dt_util.utcnow()
    cutoff = ref - timedelta(days=MARKER_DAYS)
    recent: list[dict[str, Any]] = []
    for event in events:
        when = parse_datetime_utc(event.get("created_at"))
        if when is None or when >= cutoff:
            recent.append(event)
    return recent


@callback
def _prune_markers(
    hass: HomeAssistant,
    entry: PetManagerConfigEntry,
    pet_id: str,
    keep_ids: set[str],
) -> None:
    """Remove expired potty markers from the entity registry."""
    registry = er.async_get(hass)
    prefix = f"{pet_id}_event_"
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if (
            entity.domain == "device_tracker"
            and entity.unique_id.startswith(prefix)
            and entity.unique_id not in keep_ids
        ):
            registry.async_remove(entity.entity_id)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PetManagerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up historical potty GPS markers for a pet."""
    pet_id = entry.data["pet_id"]
    pet = entry.runtime_data
    initial_events = _recent(_events(pet))
    known = {_event_id(event) for event in initial_events}
    _prune_markers(hass, entry, pet_id, {_unique_id(pet_id, e) for e in initial_events})
    async_add_entities([PetEventTracker(pet_id, event, entry.data) for event in initial_events])

    @callback
    def add_missing() -> None:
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

    entry.async_on_unload(async_dispatcher_connect(hass, f"{SIGNAL_UPDATE}_{pet_id}", add_missing))


class PetEventTracker(TrackerEntity):
    """GPS marker entity representing a geolocated pee or poop event."""

    _attr_has_entity_name = True
    _attr_source_type = SourceType.GPS
    _attr_should_poll = False

    def __init__(
        self,
        pet_id: str,
        event: dict[str, Any],
        entry_data: dict[str, Any] | None = None,
    ) -> None:
        self.pet_id = pet_id
        self.event = event
        if entry_data:
            self._attr_device_info = pet_device_info(entry_data)
        self._attr_unique_id = _unique_id(pet_id, event)
        is_pee = event.get("type") == "pee"
        # À la seconde près : deux pipis dans la même minute gardent un nom distinct.
        timestamp = str(event.get("created_at", ""))[:19].replace("T", " ")
        self._attr_translation_key = "potty_pee" if is_pee else "potty_poop"
        self._attr_translation_placeholders = {"timestamp": timestamp}
        self._attr_entity_picture = f"/pet_manager/markers/{'pee' if is_pee else 'poop'}.svg"

    @property
    def latitude(self) -> float | None:
        return self.event.get("latitude")

    @property
    def longitude(self) -> float | None:
        return self.event.get("longitude")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "pet_id": self.pet_id,
            "event_type": self.event.get("type"),
            "recorded_at": self.event.get("created_at"),
            "note": self.event.get("note", ""),
            "location_entity": self.event.get("location_entity"),
            "historical_marker": True,
        }
