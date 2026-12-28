"""Binary sensor platform for Pet Manager."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from .const import SIGNAL_UPDATE, pet_device_info
from .models import PetManagerConfigEntry, PetRuntimeData

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PetManagerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Pet Manager binary sensors for a pet config entry."""
    pet = entry.runtime_data
    async_add_entities(
        [
            PetWalkActiveBinarySensor(entry, pet),
            PetCareOverdueBinarySensor(entry, pet),
        ]
    )


class PetBaseBinarySensor(BinarySensorEntity):
    """Base binary sensor bound to a pet's runtime data."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self,
        entry: PetManagerConfigEntry,
        pet: PetRuntimeData,
        unique_suffix: str,
    ) -> None:
        self.entry = entry
        self.pet = pet
        self._attr_unique_id = f"{entry.data['pet_id']}_{unique_suffix}"
        self._attr_translation_key = unique_suffix
        self._attr_device_info = pet_device_info(entry.data)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                f"{SIGNAL_UPDATE}_{self.entry.data['pet_id']}",
                self._handle_update,
            )
        )

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()


class PetWalkActiveBinarySensor(PetBaseBinarySensor):
    """Indicates whether a walk is currently active for the pet."""

    _attr_device_class = BinarySensorDeviceClass.RUNNING

    def __init__(self, entry: PetManagerConfigEntry, pet: PetRuntimeData) -> None:
        super().__init__(entry, pet, "walk_active")

    @property
    def is_on(self) -> bool:
        return bool(self.pet.active_walk)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        walk = self.pet.active_walk or {}
        attrs: dict[str, Any] = {"pet_id": self.entry.data["pet_id"]}
        if walk:
            attrs["started_at"] = walk.get("started_at")
            attrs["distance_m"] = round(float(walk.get("distance_m") or 0), 1)
        return attrs


class PetCareOverdueBinarySensor(PetBaseBinarySensor):
    """Indicates whether the pet has any overdue health/care events."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, entry: PetManagerConfigEntry, pet: PetRuntimeData) -> None:
        super().__init__(entry, pet, "care_overdue")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_track_time_interval(
                self.hass,
                self._handle_refresh,
                timedelta(hours=1),
                cancel_on_shutdown=True,
            )
        )

    @callback
    def _handle_refresh(self, _now: Any) -> None:
        self.async_write_ha_state()

    def _overdue_records(self) -> list[dict[str, Any]]:
        today = dt_util.now().date()
        overdue: list[dict[str, Any]] = []
        for record in self.pet.records:
            if record.get("type") != "health_event" or record.get("completed"):
                continue
            try:
                due = date.fromisoformat(str(record.get("due_date", ""))[:10])
            except ValueError:
                continue
            if due < today:
                overdue.append(record)
        return overdue

    @property
    def is_on(self) -> bool:
        return bool(self._overdue_records())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        overdue = self._overdue_records()
        return {
            "pet_id": self.entry.data["pet_id"],
            "overdue_count": len(overdue),
            "overdue_titles": [str(r.get("title") or "Care") for r in overdue],
        }
