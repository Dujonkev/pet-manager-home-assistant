"""Button platform for quick Pet Manager actions (NFC tags, Assist, dashboards)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN, pet_device_info
from .models import PetManagerConfigEntry

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class PetButtonSpec:
    """Definition of a Pet Manager quick-action button."""

    key: str
    service: str
    extra_data: dict[str, Any]


BUTTON_SPECS: tuple[PetButtonSpec, ...] = (
    PetButtonSpec(key="start_walk", service="start_walk", extra_data={}),
    PetButtonSpec(key="end_walk", service="end_walk", extra_data={}),
    PetButtonSpec(key="log_pee", service="log_potty", extra_data={"potty_type": "pee"}),
    PetButtonSpec(key="log_poop", service="log_potty", extra_data={"potty_type": "poop"}),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PetManagerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Pet Manager quick-action buttons."""
    async_add_entities([PetActionButton(entry, spec) for spec in BUTTON_SPECS])


class PetActionButton(ButtonEntity):
    """Button triggering a Pet Manager service for a specific pet."""

    _attr_has_entity_name = True

    def __init__(self, entry: PetManagerConfigEntry, spec: PetButtonSpec) -> None:
        self._pet_id = entry.data["pet_id"]
        self._spec = spec
        self._attr_unique_id = f"{self._pet_id}_{spec.key}"
        self._attr_translation_key = spec.key
        self._attr_device_info = pet_device_info(entry.data)

    async def async_press(self) -> None:
        """Execute the configured Pet Manager action."""
        await self.hass.services.async_call(
            DOMAIN,
            self._spec.service,
            {"pet_id": self._pet_id, **self._spec.extra_data},
            blocking=True,
        )
