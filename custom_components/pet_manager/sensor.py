"""Sensor platform for Pet Manager."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import (
    Platform,
    UnitOfLength,
    UnitOfMass,
    UnitOfTime,
    UnitOfVolume,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util

from .const import DOMAIN, LINKED_SENSOR_OPTIONS, SIGNAL_UPDATE, pet_device_info
from .helpers import (
    MAX_EXPOSED_RECORDS,
    cap_exposed_records,
    compute_pet_age,
    parse_datetime_utc,
    strip_track,
)
from .models import PetManagerConfigEntry, PetRuntimeData
from .tractive import async_linked_options

PARALLEL_UPDATES = 0


def _cleanup_orphaned_linked_sensors(hass: HomeAssistant, entry: PetManagerConfigEntry) -> None:
    """Remove stale linked-entity sensors from entity_registry when cleared in options."""
    pet_id = entry.data["pet_id"]
    registry = er.async_get(hass)
    options = async_linked_options(hass, entry)
    for option_key, suffix, _icon in LINKED_SENSOR_OPTIONS:
        if options.get(option_key):
            continue
        unique_id = f"{pet_id}_{suffix}"
        entity_id = registry.async_get_entity_id(Platform.SENSOR, DOMAIN, unique_id)
        if entity_id is not None:
            registry.async_remove(entity_id)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PetManagerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Pet Manager sensor entities for a pet config entry."""
    pet = entry.runtime_data
    _cleanup_orphaned_linked_sensors(hass, entry)

    entities: list[SensorEntity] = [
        PetProfileSensor(entry, pet),
        PetEventsSensor(entry, pet),
        PetTotalSensor(entry, pet, "weight", UnitOfMass.KILOGRAMS),
        PetTotalSensor(entry, pet, "meal", UnitOfMass.GRAMS),
        PetTotalSensor(entry, pet, "water", UnitOfVolume.MILLILITERS),
        PetTotalSensor(entry, pet, "health_event", None),
        PetWalkSensor(entry, pet),
        PetWalkCountSensor(entry, pet),
        PetLastPottySensor(entry, pet, "pee"),
        PetLastPottySensor(entry, pet, "poop"),
        PetWeeklyWalksSensor(entry, pet),
        PetWeeklyDistanceSensor(entry, pet),
        PetNextCareSensor(entry, pet),
        PetDailyConsumptionSensor(entry, pet, "meal", "food_today", UnitOfMass.GRAMS),
        PetDailyConsumptionSensor(entry, pet, "water", "water_today", UnitOfVolume.MILLILITERS),
        PetAgeSensor(entry, pet),
        PetWalkTimeTodaySensor(entry, pet),
        PetLastMealSensor(entry, pet),
    ]

    options = async_linked_options(hass, entry)
    for option_key, suffix, icon in LINKED_SENSOR_OPTIONS:
        source_entity = options.get(option_key)
        if source_entity:
            entities.append(PetLinkedEntitySensor(entry, source_entity, suffix, icon))

    async_add_entities(entities)


class PetBaseSensor(SensorEntity):
    """Base class for Pet Manager sensors backed by PetRuntimeData."""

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


class PetProfileSensor(PetBaseSensor):
    """Diagnostic sensor exposing pet profile metadata."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, entry: PetManagerConfigEntry, pet: PetRuntimeData) -> None:
        super().__init__(entry, pet, "profile")

    @property
    def native_value(self) -> str:
        return str(self.entry.data.get("name", "Pet"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs = {
            key: self.entry.data.get(key)
            for key in ("pet_id", "species", "breed", "birth_date", "weight_kg", "photo")
        }
        if self.pet.photo_updated is not None and self.hass is not None:
            photo_entity_id = er.async_get(self.hass).async_get_entity_id(
                Platform.IMAGE, DOMAIN, f"{self.entry.data['pet_id']}_photo"
            )
            if photo_entity_id:
                photo_state = self.hass.states.get(photo_entity_id)
                if photo_state and (picture := photo_state.attributes.get("entity_picture")):
                    attrs["photo"] = picture
        return attrs


class PetEventsSensor(PetBaseSensor):
    """Expose total record count and recent lightweight summaries for the dashboard."""

    _unrecorded_attributes = frozenset({"records"})

    def __init__(self, entry: PetManagerConfigEntry, pet: PetRuntimeData) -> None:
        super().__init__(entry, pet, "events")

    @property
    def native_value(self) -> int:
        return len(self.pet.records)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        total = len(self.pet.records)
        return {
            "pet_id": self.entry.data["pet_id"],
            "total_records": total,
            "truncated": total > MAX_EXPOSED_RECORDS,
            "records": cap_exposed_records(self.pet.records, MAX_EXPOSED_RECORDS),
        }


class PetTotalSensor(PetBaseSensor):
    """Latest weight, meal, water, or total health event count."""

    def __init__(
        self,
        entry: PetManagerConfigEntry,
        pet: PetRuntimeData,
        kind: str,
        unit: str | None,
    ) -> None:
        super().__init__(entry, pet, f"{kind}_latest")
        self.kind = kind
        self._attr_native_unit_of_measurement = unit
        if kind == "weight" or kind == "meal":
            self._attr_device_class = SensorDeviceClass.WEIGHT
            self._attr_state_class = SensorStateClass.MEASUREMENT
        elif kind == "water":
            self._attr_device_class = SensorDeviceClass.VOLUME
            self._attr_state_class = SensorStateClass.TOTAL

    def _records(self) -> list[dict[str, Any]]:
        return [r for r in self.pet.records if r.get("type") == self.kind]

    @property
    def native_value(self) -> float | int | None:
        records = self._records()
        if self.kind == "health_event":
            return len(records)
        if not records:
            return None
        try:
            return float(records[-1].get("value"))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        records = self._records()
        return strip_track(records[-1]) if records else {}


class PetWalkSensor(PetBaseSensor):
    """Current walk status (enum: active / idle)."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["active", "idle"]

    def __init__(self, entry: PetManagerConfigEntry, pet: PetRuntimeData) -> None:
        super().__init__(entry, pet, "walk_status")

    @property
    def native_value(self) -> str:
        return "active" if self.pet.active_walk else "idle"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        active_walk = self.pet.active_walk or {}
        return {
            "pet_id": self.entry.data["pet_id"],
            "walk_active": bool(active_walk),
            **strip_track(active_walk),
        }


class PetPeriodicSensor(PetBaseSensor):
    """Sensor refreshed on a fixed interval (rolling windows, daily resets, elapsed times)."""

    _refresh_interval = timedelta(minutes=5)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_track_time_interval(
                self.hass,
                self._handle_refresh,
                self._refresh_interval,
                cancel_on_shutdown=True,
            )
        )

    @callback
    def _handle_refresh(self, _now: Any) -> None:
        self.async_write_ha_state()

    def _walks(self, days: int | None = None) -> list[dict[str, Any]]:
        limit = dt_util.utcnow() - timedelta(days=days) if days else None
        walks = []
        for record in self.pet.records:
            if record.get("type") != "walk":
                continue
            created = parse_datetime_utc(record.get("created_at"))
            if limit and (created is None or created < limit):
                continue
            walks.append(record)
        return walks


class PetWalkCountSensor(PetPeriodicSensor):
    """Number of completed walks today (resets automatically at midnight)."""

    _attr_state_class = SensorStateClass.TOTAL

    def __init__(self, entry: PetManagerConfigEntry, pet: PetRuntimeData) -> None:
        super().__init__(entry, pet, "walks_today")

    @property
    def native_value(self) -> int:
        today = dt_util.now().date()
        total = 0
        for record in self.pet.records:
            if record.get("type") != "walk":
                continue
            parsed = parse_datetime_utc(record.get("created_at"))
            if parsed and dt_util.as_local(parsed).date() == today:
                total += 1
        return total


class PetDailyConsumptionSensor(PetPeriodicSensor):
    """Total food (g) or water (ml) logged today (resets at midnight)."""

    _attr_state_class = SensorStateClass.TOTAL

    def __init__(
        self,
        entry: PetManagerConfigEntry,
        pet: PetRuntimeData,
        kind: str,
        suffix: str,
        unit: str,
    ) -> None:
        super().__init__(entry, pet, suffix)
        self.kind = kind
        self._attr_native_unit_of_measurement = unit
        if kind == "water":
            self._attr_device_class = SensorDeviceClass.VOLUME

    def _today_records(self) -> list[dict[str, Any]]:
        today = dt_util.now().date()
        result = []
        for record in self.pet.records:
            if record.get("type") != self.kind:
                continue
            parsed = parse_datetime_utc(record.get("created_at"))
            if parsed and dt_util.as_local(parsed).date() == today:
                result.append(record)
        return result

    @property
    def native_value(self) -> float:
        total = 0.0
        for record in self._today_records():
            try:
                total += float(record.get("value") or 0)
            except (TypeError, ValueError):
                continue
        return round(total, 1)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "pet_id": self.entry.data["pet_id"],
            "count": len(self._today_records()),
        }


class PetWalkTimeTodaySensor(PetPeriodicSensor):
    """Minutes walked today, including the walk in progress."""

    _attr_state_class = SensorStateClass.TOTAL
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_suggested_display_precision = 0
    _refresh_interval = timedelta(minutes=1)

    def __init__(self, entry: PetManagerConfigEntry, pet: PetRuntimeData) -> None:
        super().__init__(entry, pet, "walk_time_today")

    @property
    def native_value(self) -> int:
        midnight = dt_util.start_of_local_day()
        seconds = 0.0
        for record in self.pet.records:
            if record.get("type") != "walk":
                continue
            ended = parse_datetime_utc(record.get("created_at"))
            if ended and ended >= midnight:
                seconds += float(record.get("duration_seconds") or 0)
        if self.pet.active_walk:
            started = parse_datetime_utc(self.pet.active_walk.get("started_at"))
            if started:
                seconds += max(0.0, (dt_util.utcnow() - max(started, midnight)).total_seconds())
        return round(seconds / 60)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"pet_id": self.entry.data["pet_id"]}


class PetLastMealSensor(PetPeriodicSensor):
    """Timestamp of the last logged meal."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, entry: PetManagerConfigEntry, pet: PetRuntimeData) -> None:
        super().__init__(entry, pet, "last_meal")

    def _latest(self) -> tuple[Any, dict[str, Any] | None]:
        meals = [
            (when, record)
            for record in self.pet.records
            if record.get("type") == "meal"
            and (when := parse_datetime_utc(record.get("created_at"))) is not None
        ]
        return max(meals, key=lambda item: item[0]) if meals else (None, None)

    @property
    def native_value(self) -> Any:
        return self._latest()[0]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        when, record = self._latest()
        attrs: dict[str, Any] = {"pet_id": self.entry.data["pet_id"]}
        if when is not None and record is not None:
            attrs["amount_g"] = record.get("value")
            attrs["minutes_since"] = max(0, int((dt_util.utcnow() - when).total_seconds() // 60))
        return attrs


class PetAgeSensor(PetPeriodicSensor):
    """Pet age computed in years/months from the configured birth date."""

    _attr_native_unit_of_measurement = "yr"
    _attr_suggested_display_precision = 1
    _refresh_interval = timedelta(hours=12)

    def __init__(self, entry: PetManagerConfigEntry, pet: PetRuntimeData) -> None:
        super().__init__(entry, pet, "age")

    @property
    def native_value(self) -> float | None:
        age_years, _ = compute_pet_age(self.entry.data.get("birth_date"), dt_util.now().date())
        return age_years

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        _, meta = compute_pet_age(self.entry.data.get("birth_date"), dt_util.now().date())
        return {"pet_id": self.entry.data["pet_id"], **meta}


def _potty_events(pet: PetRuntimeData, kind: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for record in pet.records:
        if record.get("type") == "walk":
            events.extend(record.get("events", []))
    events.extend((pet.active_walk or {}).get("events", []))
    return [event for event in events if event.get("type") == kind and event.get("created_at")]


class PetLastPottySensor(PetPeriodicSensor):
    """Timestamp of the last pee or poop event."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, entry: PetManagerConfigEntry, pet: PetRuntimeData, kind: str) -> None:
        super().__init__(entry, pet, f"last_{kind}")
        self.kind = kind

    def _latest(self) -> tuple[Any, dict[str, Any] | None]:
        events = _potty_events(self.pet, self.kind)
        dated = [(parse_datetime_utc(e.get("created_at")), e) for e in events]
        valid = [(d, e) for d, e in dated if d is not None]
        return max(valid, key=lambda item: item[0]) if valid else (None, None)

    @property
    def native_value(self) -> Any:
        return self._latest()[0]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        when, event = self._latest()
        attrs: dict[str, Any] = {"pet_id": self.entry.data["pet_id"]}
        if when is None or event is None:
            return attrs
        attrs["minutes_since"] = max(0, int((dt_util.utcnow() - when).total_seconds() // 60))
        if event.get("latitude") is not None:
            attrs["latitude"] = event["latitude"]
            attrs["longitude"] = event["longitude"]
        return attrs


class PetWeeklyWalksSensor(PetPeriodicSensor):
    """Number of walks over a rolling 7-day window, with summary attributes."""

    _attr_native_unit_of_measurement = "walks"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, entry: PetManagerConfigEntry, pet: PetRuntimeData) -> None:
        super().__init__(entry, pet, "walks_7d")

    @property
    def native_value(self) -> int:
        return len(self._walks(7))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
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
    """Total walk distance over a rolling 7-day window."""

    _attr_device_class = SensorDeviceClass.DISTANCE
    _attr_native_unit_of_measurement = UnitOfLength.KILOMETERS
    _attr_suggested_display_precision = 2
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, entry: PetManagerConfigEntry, pet: PetRuntimeData) -> None:
        super().__init__(entry, pet, "walk_distance_7d")

    @property
    def native_value(self) -> float:
        meters = sum(float(w.get("distance_m") or 0) for w in self._walks(7))
        return round(meters / 1000, 3)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        walk = self.pet.active_walk or {}
        return {
            "pet_id": self.entry.data["pet_id"],
            "current_walk_distance_m": round(walk.get("distance_m", 0)) if walk else None,
        }


class PetNextCareSensor(PetPeriodicSensor):
    """Due date of the next uncompleted health/care event."""

    _attr_device_class = SensorDeviceClass.DATE
    _refresh_interval = timedelta(hours=1)

    def __init__(self, entry: PetManagerConfigEntry, pet: PetRuntimeData) -> None:
        super().__init__(entry, pet, "next_care")

    def _pending(self) -> list[tuple[date, dict[str, Any]]]:
        pending: list[tuple[date, dict[str, Any]]] = []
        for record in self.pet.records:
            if record.get("type") != "health_event" or record.get("completed"):
                continue
            try:
                due = date.fromisoformat(str(record.get("due_date", ""))[:10])
            except ValueError:
                continue
            pending.append((due, record))
        return sorted(pending, key=lambda item: item[0])

    @property
    def native_value(self) -> date | None:
        pending = self._pending()
        return pending[0][0] if pending else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        pending = self._pending()
        today = dt_util.now().date()
        attrs: dict[str, Any] = {
            "pet_id": self.entry.data["pet_id"],
            "pending_count": len(pending),
            "overdue_count": sum(1 for due, _ in pending if due < today),
        }
        if pending:
            due, record = pending[0]
            attrs.update(
                {
                    "event_id": record.get("id"),
                    "title": record.get("title"),
                    "category": record.get("category"),
                    "days_left": (due - today).days,
                    "repeat_days": record.get("repeat_days"),
                }
            )
        return attrs


class PetLinkedEntitySensor(SensorEntity):
    """Mirror a linked tracker, feeder, or fountain entity onto the pet device."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self,
        entry: PetManagerConfigEntry,
        source_entity: str,
        suffix: str,
        icon: str,
    ) -> None:
        self.source_entity = source_entity
        self.pet_id = entry.data["pet_id"]
        self._attr_unique_id = f"{entry.data['pet_id']}_{suffix}"
        self._attr_translation_key = suffix
        self._attr_icon = icon
        self._attr_device_info = pet_device_info(entry.data)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_track_state_change_event(
                self.hass, [self.source_entity], self._handle_source_change
            )
        )

    @callback
    def _handle_source_change(self, _event: Any) -> None:
        self.async_write_ha_state()

    @property
    def native_value(self) -> float | str | None:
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
    def native_unit_of_measurement(self) -> str | None:
        state = self.hass.states.get(self.source_entity)
        return state.attributes.get("unit_of_measurement") if state else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        state = self.hass.states.get(self.source_entity)
        if not state:
            return {
                "source_entity": self.source_entity,
                "pet_manager_pet_id": self.pet_id,
            }
        return {
            "source_entity": self.source_entity,
            "pet_manager_pet_id": self.pet_id,
            "source_friendly_name": state.attributes.get("friendly_name"),
            "source_last_changed": state.last_changed.isoformat(),
        }
