from __future__ import annotations

from datetime import date, timedelta

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.util import dt as dt_util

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
        PetLastPottySensor(entry, pet, "pee"),
        PetLastPottySensor(entry, pet, "poop"),
        PetWeeklyWalksSensor(entry, pet),
        PetWeeklyDistanceSensor(entry, pet),
        PetNextCareSensor(entry, pet),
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
        # Le tracé GPS complet reste dans le stockage : il alourdirait inutilement l'état.
        records = [
            {k: v for k, v in record.items() if k != "track"} for record in self.pet["records"]
        ]
        return {"pet_id": self.entry.data["pet_id"], "records": records}


class PetTotalSensor(PetBaseSensor):
    def __init__(self, entry, pet, kind, name, unit):
        super().__init__(entry, pet, f"{kind}_latest")
        self.kind = kind
        self._attr_name = name
        self._attr_native_unit_of_measurement = unit
        if kind == "weight":
            # Statistiques à long terme : courbe de poids sur plusieurs mois.
            self._attr_device_class = SensorDeviceClass.WEIGHT
            self._attr_state_class = SensorStateClass.MEASUREMENT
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
            **{k: v for k, v in active_walk.items() if k != "track"},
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


class PetPeriodicSensor(PetBaseSensor):
    """Capteur recalculé aussi à intervalle régulier (fenêtres glissantes, durées écoulées)."""

    _refresh_interval = timedelta(minutes=5)

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(async_track_time_interval(
            self.hass, self._handle_refresh, self._refresh_interval
        ))

    @callback
    def _handle_refresh(self, _now) -> None:
        # Doit rester un @callback : il tourne dans la boucle d'événements de Home Assistant.
        self.async_write_ha_state()

    def _walks(self, days: int | None = None):
        limit = dt_util.now() - timedelta(days=days) if days else None
        walks = []
        for record in self.pet["records"]:
            if record.get("type") != "walk":
                continue
            created = dt_util.parse_datetime(record.get("created_at", ""))
            if limit and (created is None or created < limit):
                continue
            walks.append(record)
        return walks


def _potty_events(pet, kind):
    events = []
    for record in pet["records"]:
        if record.get("type") == "walk":
            events.extend(record.get("events", []))
    events.extend((pet.get("active_walk") or {}).get("events", []))
    return [event for event in events if event.get("type") == kind and event.get("created_at")]


class PetLastPottySensor(PetPeriodicSensor):
    """Heure du dernier pipi ou du dernier caca (utile dans les automatisations)."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, entry, pet, kind):
        super().__init__(entry, pet, f"last_{kind}")
        self.kind = kind
        self._attr_name = "Dernier pipi" if kind == "pee" else "Dernier caca"
        self._attr_icon = "mdi:water" if kind == "pee" else "mdi:emoticon-poop"

    def _latest(self):
        events = _potty_events(self.pet, self.kind)
        dated = [(dt_util.parse_datetime(e["created_at"]), e) for e in events]
        dated = [(d, e) for d, e in dated if d is not None]
        return max(dated, key=lambda item: item[0]) if dated else (None, None)

    @property
    def native_value(self):
        return self._latest()[0]

    @property
    def extra_state_attributes(self):
        when, event = self._latest()
        attrs = {"pet_id": self.entry.data["pet_id"]}
        if when is None:
            return attrs
        attrs["minutes_since"] = int((dt_util.now() - when).total_seconds() // 60)
        if event.get("latitude") is not None:
            attrs["latitude"] = event["latitude"]
            attrs["longitude"] = event["longitude"]
        return attrs


class PetWeeklyWalksSensor(PetPeriodicSensor):
    """Nombre de promenades sur 7 jours glissants, avec le bilan en attributs."""

    _attr_name = "Promenades (7 jours)"
    _attr_icon = "mdi:chart-timeline-variant"
    _attr_native_unit_of_measurement = "promenades"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, entry, pet):
        super().__init__(entry, pet, "walks_7d")

    @property
    def native_value(self):
        return len(self._walks(7))

    @property
    def extra_state_attributes(self):
        walks = self._walks(7)
        durations = [int(w.get("duration_seconds") or 0) for w in walks]
        total = sum(durations)
        return {
            "pet_id": self.entry.data["pet_id"],
            "total_duration_min": round(total / 60),
            "average_duration_min": round(total / len(walks) / 60) if walks else 0,
            "longest_duration_min": round(max(durations) / 60) if durations else 0,
            "distance_km": round(sum(float(w.get("distance_m") or 0) for w in walks) / 1000, 2),
            "pee_count": sum(int(w.get("pee_count") or 0) for w in walks),
            "poop_count": sum(int(w.get("poop_count") or 0) for w in walks),
            "walks_per_day": round(len(walks) / 7, 1),
        }


class PetWeeklyDistanceSensor(PetPeriodicSensor):
    """Distance parcourue en promenade sur 7 jours glissants."""

    _attr_name = "Distance promenades (7 jours)"
    _attr_icon = "mdi:map-marker-distance"
    _attr_device_class = SensorDeviceClass.DISTANCE
    _attr_native_unit_of_measurement = "km"
    _attr_suggested_display_precision = 2
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, entry, pet):
        super().__init__(entry, pet, "walk_distance_7d")

    @property
    def native_value(self):
        meters = sum(float(w.get("distance_m") or 0) for w in self._walks(7))
        return round(meters / 1000, 3)

    @property
    def extra_state_attributes(self):
        walk = self.pet.get("active_walk") or {}
        return {
            "pet_id": self.entry.data["pet_id"],
            "current_walk_distance_m": round(walk.get("distance_m", 0)) if walk else None,
        }


class PetNextCareSensor(PetPeriodicSensor):
    """Date du prochain soin à faire (non marqué comme fait)."""

    _attr_name = "Prochain soin"
    _attr_icon = "mdi:calendar-heart"
    _attr_device_class = SensorDeviceClass.DATE
    _refresh_interval = timedelta(hours=1)

    def __init__(self, entry, pet):
        super().__init__(entry, pet, "next_care")

    def _pending(self):
        pending = []
        for record in self.pet["records"]:
            if record.get("type") != "health_event" or record.get("completed"):
                continue
            try:
                due = date.fromisoformat(str(record.get("due_date", ""))[:10])
            except ValueError:
                continue
            pending.append((due, record))
        return sorted(pending, key=lambda item: item[0])

    @property
    def native_value(self):
        pending = self._pending()
        return pending[0][0] if pending else None

    @property
    def extra_state_attributes(self):
        pending = self._pending()
        today = dt_util.now().date()
        attrs = {
            "pet_id": self.entry.data["pet_id"],
            "pending_count": len(pending),
            "overdue_count": sum(1 for due, _ in pending if due < today),
        }
        if pending:
            due, record = pending[0]
            attrs.update({
                "event_id": record.get("id"),
                "title": record.get("title"),
                "category": record.get("category"),
                "days_left": (due - today).days,
                "repeat_days": record.get("repeat_days"),
            })
        return attrs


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
