from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.event import async_track_state_change_event

from .const import (
    DOMAIN, SIGNAL_UPDATE, CONF_TRACKER_ACTIVITY, CONF_TRACKER_BATTERY,
    CONF_SHARED_FEEDER_REMAINING, CONF_SHARED_FEEDER_BATTERY,
    CONF_SHARED_FEEDER_PORTIONS, CONF_SHARED_FOUNTAIN_LEVEL,
    CONF_SHARED_FOUNTAIN_LEAK, CONF_SHARED_FEEDER_BOWL_1,
    CONF_SHARED_FEEDER_BOWL_2, pet_device_info,
)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities):
    pet = hass.data[DOMAIN]["pets"][entry.data["pet_id"]]
    entities = [
        PetProfileSensor(entry, pet),
        PetEventsSensor(entry, pet),
        PetTotalSensor(entry, pet, "weight", "Dernier poids", "kg"),
        PetTotalSensor(entry, pet, "meal", "Dernier repas enregistré", "g"),
        PetTotalSensor(entry, pet, "water", "Dernière eau enregistrée", "ml"),
        PetTotalSensor(entry, pet, "health_event", "Événements santé", None),
        PetWalkSensor(entry, pet),
        PetWalkCountSensor(entry, pet),
    ]
    for option_key, suffix, name, icon in (
        (CONF_TRACKER_BATTERY, "tracker_battery", "Batterie du traceur", "mdi:battery"),
        (CONF_TRACKER_ACTIVITY, "tracker_activity", "Activité du traceur", "mdi:run"),
    ):
        source_entity = entry.options.get(option_key)
        if source_entity:
            entities.append(PetLinkedEntitySensor(entry, source_entity, suffix, name, icon))
    # Appareils partagés (distributeur, fontaine) : créés pour chaque animal qui les a configurés.
    for option_key, suffix, name, icon in (
        (CONF_SHARED_FEEDER_REMAINING, "s30d_food_remaining", "Distributeur · Nourriture restante", "mdi:food"),
        (CONF_SHARED_FEEDER_BATTERY, "s30d_battery", "Distributeur · Batterie", "mdi:battery"),
        (CONF_SHARED_FEEDER_PORTIONS, "s30d_manual_portions", "Distributeur · Portions réglées", "mdi:counter"),
        (CONF_SHARED_FOUNTAIN_LEVEL, "fountain_water_level", "Fontaine · Niveau d'eau", "mdi:water"),
        (CONF_SHARED_FOUNTAIN_LEAK, "fountain_leak", "Fontaine · Détection de fuite", "mdi:water-alert"),
        (CONF_SHARED_FEEDER_BOWL_1, "s30d_bowl_1", "Distributeur · Bol 1", "mdi:bowl"),
        (CONF_SHARED_FEEDER_BOWL_2, "s30d_bowl_2", "Distributeur · Bol 2", "mdi:bowl"),
    ):
        source_entity = entry.options.get(option_key)
        if source_entity:
            entities.append(PetLinkedEntitySensor(entry, source_entity, suffix, name, icon))
    async_add_entities(entities)


class PetBaseSensor(SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, entry, pet, unique_suffix: str):
        self.entry, self.pet = entry, pet
        self._attr_unique_id = f"{entry.data['pet_id']}_{unique_suffix}"
        self._attr_device_info = pet_device_info(entry.data)

    async def async_added_to_hass(self):
        self.async_on_remove(async_dispatcher_connect(
            self.hass,
            f"{SIGNAL_UPDATE}_{self.entry.data['pet_id']}",
            self._handle_update,
        ))

    @callback
    def _handle_update(self):
        self.async_write_ha_state()


class PetProfileSensor(PetBaseSensor):
    _attr_name = "Profil"
    _attr_icon = "mdi:paw"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, entry, pet):
        super().__init__(entry, pet, "profile")

    @property
    def native_value(self):
        return self.entry.data.get("name", "Animal")

    @property
    def extra_state_attributes(self):
        return {
            key: self.entry.data.get(key)
            for key in ("pet_id", "species", "breed", "birth_date", "weight_kg", "photo")
        }


class PetEventsSensor(PetBaseSensor):
    """Expose the complete event journal for the management dashboard."""

    _attr_name = "Événements"
    _attr_icon = "mdi:clipboard-list"

    def __init__(self, entry, pet):
        super().__init__(entry, pet, "events")

    @property
    def native_value(self):
        return len(self.pet["records"])

    @property
    def extra_state_attributes(self):
        return {"pet_id": self.entry.data["pet_id"], "records": self.pet["records"]}


class PetTotalSensor(PetBaseSensor):
    def __init__(self, entry, pet, kind, name, unit):
        super().__init__(entry, pet, f"{kind}_latest")
        self.kind = kind
        self._attr_name = name
        self._attr_native_unit_of_measurement = unit
        self._attr_icon = (
            "mdi:scale" if kind == "weight"
            else "mdi:food" if kind == "meal"
            else "mdi:water" if kind == "water"
            else "mdi:medical-bag"
        )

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

    def __init__(self, entry, pet):
        super().__init__(entry, pet, "walk_status")

    @property
    def native_value(self):
        return "En cours" if self.pet.get("active_walk") else "À l'arrêt"

    @property
    def extra_state_attributes(self):
        active_walk = self.pet.get("active_walk") or {}
        return {
            "pet_id": self.entry.data["pet_id"],
            "walk_active": bool(active_walk),
            **active_walk,
        }


class PetWalkCountSensor(PetBaseSensor):
    _attr_name = "Promenades aujourd'hui"
    _attr_icon = "mdi:calendar-check"

    def __init__(self, entry, pet):
        super().__init__(entry, pet, "walks_today")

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


class PetLinkedEntitySensor(SensorEntity):
    """Expose the selected battery/activity sensor as a Pet Manager entity."""

    _attr_has_entity_name = True

    def __init__(self, entry, source_entity: str, suffix: str, name: str, icon: str):
        self.source_entity = source_entity
        self.pet_id = entry.data["pet_id"]
        self._attr_unique_id = f"{entry.data['pet_id']}_{suffix}"
        self._attr_name = name
        self._attr_icon = icon
        self._attr_device_info = pet_device_info(entry.data)

    async def async_added_to_hass(self):
        self.async_on_remove(async_track_state_change_event(
            self.hass, [self.source_entity], self._handle_source_change
        ))

    @callback
    def _handle_source_change(self, event):
        self.async_write_ha_state()

    @property
    def native_value(self):
        state = self.hass.states.get(self.source_entity)
        if state is None or state.state in ("unknown", "unavailable"):
            return None
        unit = state.attributes.get("unit_of_measurement")
        if unit is not None:
            try:
                return float(state.state)
            except (TypeError, ValueError):
                return None
        return state.state

    @property
    def native_unit_of_measurement(self):
        state = self.hass.states.get(self.source_entity)
        return state.attributes.get("unit_of_measurement") if state else None

    @property
    def extra_state_attributes(self):
        state = self.hass.states.get(self.source_entity)
        if not state:
            return {"source_entity": self.source_entity}
        return {
            "source_entity": self.source_entity,
            "pet_manager_pet_id": self.pet_id,
            "source_friendly_name": state.attributes.get("friendly_name"),
            "source_last_changed": state.last_changed.isoformat(),
        }
