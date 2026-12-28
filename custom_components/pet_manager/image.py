"""Image platform for Pet Manager (authenticated pet profile photos)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import PHOTOS_DIR, SIGNAL_UPDATE, pet_device_info
from .models import PetManagerConfigEntry, PetRuntimeData

PARALLEL_UPDATES = 0


def _read_photo_file(photos_path: str, pet_id: str) -> bytes | None:
    """Read a private pet photo from disk (runs in the executor)."""
    photos_dir = Path(photos_path).resolve()
    photo_path = (photos_dir / f"{pet_id}.jpg").resolve()
    if not photo_path.is_relative_to(photos_dir) or not photo_path.is_file():
        return None
    return photo_path.read_bytes()


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PetManagerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Pet Manager image entity for a pet config entry."""
    async_add_entities([PetPhotoImage(hass, entry, entry.runtime_data)])


class PetPhotoImage(ImageEntity):
    """Authenticated image entity serving a pet's private profile photo."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_content_type = "image/jpeg"
    _attr_translation_key = "photo"

    def __init__(
        self,
        hass: HomeAssistant,
        entry: PetManagerConfigEntry,
        pet: PetRuntimeData,
    ) -> None:
        super().__init__(hass)
        self.entry = entry
        self.pet = pet
        self._attr_unique_id = f"{entry.data['pet_id']}_photo"
        self._attr_device_info = pet_device_info(entry.data)
        self._attr_image_last_updated = pet.photo_updated

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"pet_id": self.entry.data["pet_id"]}

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                f"{SIGNAL_UPDATE}_{self.entry.data['pet_id']}",
                self._handle_update,
            )
        )

    @callback
    def _handle_update(self) -> None:
        self._attr_image_last_updated = self.pet.photo_updated
        self.async_write_ha_state()

    async def async_image(self) -> bytes | None:
        """Return JPEG bytes for the pet's private photo."""
        return await self.hass.async_add_executor_job(
            _read_photo_file,
            self.hass.config.path(PHOTOS_DIR),
            self.entry.data["pet_id"],
        )
