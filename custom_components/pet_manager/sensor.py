from __future__ import annotations

from datetime import timedelta

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.entity import EntityCategory

from .const import DOMAIN, SIGNAL_UPDATE


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities):
    pet = hass.data[DOMAIN]["pets"][entry.data["pet_id"]]
    entities = [
        PetProfileSensor(entry, pet),
        PetTotalSensor(entry, pet, "weight", "Dernier poids", "kg"),
        PetTotalSensor(entry, pet, "meal", "Dernier repas enregistré", "g"),
        PetTotalSensor(entry, pet, "water", "Dernière eau enregistrée", "ml"),
        PetTotalSensor(entry, pet, "health_event", "Événements santé", None),
        PetWalkSensor(entry, pet),
        PetWalkCountSensor(entry, pet),
    ]
    async_add_entities(entities)


class PetBaseSensor(SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, entry, pet):
        self.entry, self.pet = entry, pet
        self._attr_unique_id = f"{entry.data['pet_id']}_{self.__class__.__name__.lower()}"

    async def async_added_to_hass(self):
        self.async_on_remove(self.hass.bus.async_listen(
            f"{SIGNAL_UPDATE}_{self.entry.data['pet_id']}", self._handle_update
        ))

    @callback
    def _handle_update(self, event):
        self.async_write_ha_state()


class PetProfileSensor(PetBaseSensor):
    _attr_name = "Profil"
    _attr_icon = "mdi:paw"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self):
        return self.entry.data.get("name", "Animal")

    @property
    def extra_state_attributes(self):
        return {k: self.entry.data.get(k) for k in ("pet_id", "species", "breed", "birth_date", "weight_kg", "photo")}


class PetTotalSensor(PetBaseSensor):
    def __init__(self, entry, pet, kind, name, unit):
        super().__init__(entry, pet)
        self.kind, self._attr_name, self._attr_native_unit_of_measurement = kind, name, unit
        self._attr_icon = "mdi:scale" if kind == "weight" else "mdi:food" if kind == "meal" else "mdi:water" if kind == "water" else "mdi:medical-bag"

    def _records(self):
        return [r for r in self.pet["records"] if r.get("type") == self.kind]

    @property
    def native_value(self):
        records = self._records()
        if self.kind == "health_event":
            return len(records)
        if not records:
            return None
        try:
            return float(records[-1].get("value"))
        except (TypeError, ValueError):
            return None

    @property
    def extra_state_attributes(self):
        records = self._records()
        return records[-1] if records else {}


class PetWalkSensor(PetBaseSensor):
    _attr_name = "Promenade en cours"
    _attr_icon = "mdi:walk"

    @property
    def native_value(self):
        return "En cours" if self.pet.get("active_walk") else "À l'arrêt"

    @property
    def extra_state_attributes(self):
        return self.pet.get("active_walk") or {}


class PetWalkCountSensor(PetBaseSensor):
    _attr_name = "Promenades aujourd'hui"
    _attr_icon = "mdi:calendar-check"

    @property
    def native_value(self):
        from homeassistant.util import dt as dt_util
        today = dt_util.now().date()
        total = 0
        for record in self.pet["records"]:
            if record.get("type") != "walk":
                continue
            parsed = dt_util.parse_datetime(record.get("created_at", ""))
            if parsed and dt_util.as_local(parsed).date() == today:
                total += 1
        return total
