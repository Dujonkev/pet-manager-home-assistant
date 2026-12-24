"""Pet Manager custom integration for Home Assistant."""

from __future__ import annotations

from datetime import date, datetime, timedelta
import json
import logging
from pathlib import Path
from typing import Any
import uuid

import voluptuous as vol

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import Event, HomeAssistant, ServiceCall, SupportsResponse, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_change,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CONF_CARE_NOTIFY_SERVICE,
    CONF_TRACKER,
    CONF_WALK_LOCATION,
    DOMAIN,
    PLATFORMS,
    SIGNAL_UPDATE,
    STORAGE_VERSION,
)
from .helpers import (
    PhotoValidationError,
    add_track_point,
    build_veterinary_summary,
    downsample_track,
    haversine_m,
    parse_datetime_utc,
    strip_track,
    validate_photo_input,
)
from .models import PetManagerConfigEntry, PetRuntimeData
from .repairs import (
    async_clear_linked_entity_issues,
    async_schedule_linked_entity_check,
)

__all__ = [
    "PetManagerConfigEntry",
    "PetRuntimeData",
    "add_track_point",
    "async_setup",
    "async_setup_entry",
    "async_unload_entry",
    "downsample_track",
    "haversine_m",
]

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

TRACK_SAVE_DELAY_S = 10.0

SERVICES = (
    "log_weight",
    "log_meal",
    "log_water",
    "add_health_event",
    "complete_care",
    "start_walk",
    "log_potty",
    "end_walk",
    "edit_event",
    "delete_event",
    "update_profile",
    "delete_profile",
    "get_events",
    "get_walk_track",
    "export_summary",
)


def _read_manifest_version() -> str:
    manifest_path = Path(__file__).parent / "manifest.json"
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        return str(data.get("version", "0.11.0"))
    except (OSError, ValueError):
        return "0.11.0"


def _delete_photo_file(www_path: str, pet_id: str) -> None:
    """Delete a pet photo from the www dir (runs in the executor)."""
    www_dir = Path(www_path).resolve()
    photo_path = (www_dir / f"{pet_id}.jpg").resolve()
    if photo_path.is_relative_to(www_dir):
        photo_path.unlink(missing_ok=True)


def _write_photo_file(photo_path: Path, image_bytes: bytes) -> None:
    photo_path.parent.mkdir(parents=True, exist_ok=True)
    photo_path.write_bytes(image_bytes)


def _get_loaded_pets(hass: HomeAssistant) -> list[PetRuntimeData]:
    return [
        entry.runtime_data
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED and hasattr(entry, "runtime_data")
    ]


def _get_pet(hass: HomeAssistant, pet_id: str) -> PetRuntimeData:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if (
            entry.state is ConfigEntryState.LOADED
            and entry.data.get("pet_id") == pet_id
            and hasattr(entry, "runtime_data")
        ):
            return entry.runtime_data
    raise ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key="unknown_pet",
        translation_placeholders={"pet_id": pet_id},
    )


async def _async_save_unlocked(hass: HomeAssistant, pet: PetRuntimeData) -> None:
    """Persist immediately while the caller already holds `pet.lock`."""
    pet.dirty = False
    await pet.store.async_save(pet.serialize())
    async_dispatcher_send(hass, f"{SIGNAL_UPDATE}_{pet.entry.data['pet_id']}")


async def _async_save(hass: HomeAssistant, pet: PetRuntimeData) -> None:
    """Persist immediately under the per-pet lock."""
    async with pet.lock:
        await _async_save_unlocked(hass, pet)


def _schedule_delayed_save_unlocked(
    hass: HomeAssistant, pet: PetRuntimeData, delay: float = TRACK_SAVE_DELAY_S
) -> None:
    """Schedule a debounced storage write while the caller holds `pet.lock`."""
    pet.dirty = True
    pet.store.async_delay_save(pet.serialize, delay)
    async_dispatcher_send(hass, f"{SIGNAL_UPDATE}_{pet.entry.data['pet_id']}")


def _location_entity(pet: PetRuntimeData) -> str | None:
    options = pet.entry.options
    return options.get(CONF_WALK_LOCATION) or options.get(CONF_TRACKER)


def _stop_walk_tracking(pet: PetRuntimeData) -> None:
    if pet.track_unsub is not None:
        pet.track_unsub()
        pet.track_unsub = None


def _start_walk_tracking(hass: HomeAssistant, pet: PetRuntimeData) -> None:
    """Track the configured location entity during an active walk."""
    _stop_walk_tracking(pet)
    entity_id = _location_entity(pet)
    if not entity_id or not pet.active_walk:
        return

    def _point_from_state(state: Any) -> bool:
        if state is None or pet.active_walk is None:
            return False
        lat = state.attributes.get("latitude")
        lon = state.attributes.get("longitude")
        if lat is None or lon is None:
            return False
        accuracy = state.attributes.get("gps_accuracy")
        return add_track_point(
            pet.active_walk,
            float(lat),
            float(lon),
            float(accuracy) if accuracy is not None else None,
            recorded_at=dt_util.utcnow(),
        )

    _point_from_state(hass.states.get(entity_id))

    async def _changed(event: Any) -> None:
        async with pet.lock:
            if pet.active_walk and _point_from_state(event.data.get("new_state")):
                _schedule_delayed_save_unlocked(hass, pet)

    pet.track_unsub = async_track_state_change_event(hass, [entity_id], _changed)


async def async_setup(hass: HomeAssistant, config: dict[str, Any]) -> bool:
    """Set up the Pet Manager integration (static assets, services, daily timer)."""
    www = Path(__file__).parent / "www"
    card_path = www / "pet-manager-card.js"
    markers_dir = www / "markers"
    vendor_dir = www / "vendor"

    if hass.http is not None and await hass.async_add_executor_job(card_path.is_file):
        version = await hass.async_add_executor_job(_read_manifest_version)
        static_paths = [
            StaticPathConfig("/pet_manager/pet-manager-card.js", str(card_path), True),
            StaticPathConfig("/pet_manager/markers", str(markers_dir), True),
        ]
        if await hass.async_add_executor_job(vendor_dir.is_dir):
            static_paths.append(StaticPathConfig("/pet_manager/vendor", str(vendor_dir), True))
        await hass.http.async_register_static_paths(static_paths)
        # Sans le frontend (tests, installations minimales), la carte n'a rien à charger.
        if "frontend" in hass.config.components:
            add_extra_js_url(hass, f"/pet_manager/pet-manager-card.js?v={version}")

    if not hass.services.has_service(DOMAIN, "get_events"):
        _register_services(hass)

        @callback
        def _daily_reminders(now: datetime) -> None:
            hass.async_create_task(_async_check_care_reminders(hass, now))

        unsub = async_track_time_change(hass, _daily_reminders, hour=8, minute=0, second=0)

        @callback
        def _stop_reminders(_event: Event) -> None:
            unsub()

        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, _stop_reminders)

    return True


async def async_setup_entry(hass: HomeAssistant, entry: PetManagerConfigEntry) -> bool:
    """Set up a single pet profile from a config entry."""
    pet_id = entry.data["pet_id"]
    store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, f"{DOMAIN}_{pet_id}")
    saved = await store.async_load() or {"records": [], "active_walk": None}
    records: list[dict[str, Any]] = saved.get("records", [])

    migrated = False
    for record in records:
        if "id" not in record:
            record["id"] = uuid.uuid4().hex
            migrated = True
    if migrated:
        saved["records"] = records
        await store.async_save(saved)

    initial_weight = entry.data.get("weight_kg")
    if not records and initial_weight is not None:
        records.append(
            {
                "id": uuid.uuid4().hex,
                "type": "weight",
                "value": float(initial_weight),
                "unit": "kg",
                "note": "Initial profile weight",
                "created_at": dt_util.now().isoformat(),
            }
        )
        saved["records"] = records
        await store.async_save(saved)

    pet = PetRuntimeData(
        entry=entry,
        store=store,
        records=records,
        active_walk=saved.get("active_walk"),
    )
    entry.runtime_data = pet

    if pet.active_walk:
        _start_walk_tracking(hass, pet)

    # Check care reminders ONLY for this newly loaded pet (never looping all pets).
    hass.async_create_task(_async_check_pet_care_reminders(hass, pet, dt_util.now()))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    async_schedule_linked_entity_check(hass, entry)
    return True


async def _async_update_listener(hass: HomeAssistant, entry: PetManagerConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: PetManagerConfigEntry) -> bool:
    """Unload a pet profile config entry and flush pending debounced writes."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        pet = entry.runtime_data
        _stop_walk_tracking(pet)
        async with pet.lock:
            if pet.dirty:
                pet.dirty = False
                await pet.store.async_save(pet.serialize())
        async_clear_linked_entity_issues(hass, entry)
    return unloaded


async def _async_check_pet_care_reminders(
    hass: HomeAssistant, pet: PetRuntimeData, now: datetime
) -> None:
    """Create one persistent notification when a scheduled care event is due for a pet."""
    to_notify: list[tuple[str, str, str, str | None]] = []
    pet_id = pet.entry.data["pet_id"]
    animal = pet.entry.data.get("name", "Pet")
    notify_service = pet.entry.options.get(CONF_CARE_NOTIFY_SERVICE)

    async with pet.lock:
        changed = False
        for record in pet.records:
            due = record.get("due_date")
            if (
                record.get("type") != "health_event"
                or not due
                or record.get("reminder_sent")
                or record.get("completed")
            ):
                continue
            try:
                due_date = date.fromisoformat(str(due)[:10])
            except ValueError:
                continue
            if due_date > now.date() or (
                due_date == now.date() and (now.hour, now.minute) < (8, 0)
            ):
                continue

            # Mark BEFORE releasing lock / awaiting service calls to prevent duplicate reminders.
            record["reminder_sent"] = True
            changed = True
            title = record.get("title", "Scheduled care")
            notification_title = f"Pet Manager · {animal}"
            notification_message = f"{title} — {due_date.isoformat()}."
            notification_id = f"pet_manager_{pet_id}_{record['id']}"
            to_notify.append(
                (notification_id, notification_title, notification_message, notify_service)
            )
        if changed:
            await _async_save_unlocked(hass, pet)

    for notification_id, notification_title, notification_message, service_name in to_notify:
        if hass.services.has_service("persistent_notification", "create"):
            try:
                await hass.services.async_call(
                    "persistent_notification",
                    "create",
                    {
                        "title": notification_title,
                        "message": notification_message,
                        "notification_id": notification_id,
                    },
                    blocking=True,
                )
            except HomeAssistantError:
                _LOGGER.exception("Unable to create persistent notification %s", notification_id)
        if service_name and "." in service_name:
            notify_domain, notify_name = service_name.split(".", 1)
            if hass.services.has_service(notify_domain, notify_name):
                try:
                    await hass.services.async_call(
                        notify_domain,
                        notify_name,
                        {"title": notification_title, "message": notification_message},
                        blocking=True,
                    )
                except HomeAssistantError:
                    _LOGGER.exception("Unable to send Pet Manager reminder via %s", service_name)


async def _async_check_care_reminders(hass: HomeAssistant, now: datetime) -> None:
    """Check due care reminders across all loaded pets."""
    for pet in _get_loaded_pets(hass):
        await _async_check_pet_care_reminders(hass, pet, now)


def _register_services(hass: HomeAssistant) -> None:
    async def dismiss_reminder(pet: PetRuntimeData, record: dict[str, Any]) -> None:
        if record.get("reminder_sent") and hass.services.has_service(
            "persistent_notification", "dismiss"
        ):
            await hass.services.async_call(
                "persistent_notification",
                "dismiss",
                {"notification_id": (f"pet_manager_{pet.entry.data['pet_id']}_{record['id']}")},
                blocking=True,
            )

    async def add_record(call: ServiceCall, kind: str, value_key: str | None = None) -> None:
        pet = _get_pet(hass, call.data["pet_id"])
        record: dict[str, Any] = {
            "id": uuid.uuid4().hex,
            "type": kind,
            "created_at": dt_util.now().isoformat(),
            "note": call.data.get("note", ""),
        }
        if value_key:
            record["value"] = call.data[value_key]
            record["unit"] = {"weight": "kg", "meal": "g", "water": "ml"}[kind]
        for key in ("category", "title", "description", "due_date", "repeat_days"):
            if key in call.data:
                record[key] = call.data[key]
        async with pet.lock:
            pet.records.append(record)
            await _async_save_unlocked(hass, pet)
        if kind == "health_event":
            await _async_check_pet_care_reminders(hass, pet, dt_util.now())

    async def edit_event(call: ServiceCall) -> None:
        pet = _get_pet(hass, call.data["pet_id"])
        record_to_dismiss: dict[str, Any] | None = None
        is_health = False

        async with pet.lock:
            record = next((r for r in pet.records if r.get("id") == call.data["event_id"]), None)
            if record is None:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="event_not_found",
                )
            reminder_changed = any(
                key in call.data and call.data[key] != record.get(key)
                for key in ("title", "due_date")
            )
            if reminder_changed:
                if record.get("reminder_sent"):
                    record_to_dismiss = dict(record)
                record.pop("reminder_sent", None)

            for key in ("title", "description", "category", "note", "value"):
                if key in call.data:
                    record[key] = call.data[key]

            if "due_date" in call.data:
                if call.data["due_date"]:
                    record["due_date"] = call.data["due_date"]
                else:
                    record.pop("due_date", None)

            if "repeat_days" in call.data:
                if call.data["repeat_days"]:
                    record["repeat_days"] = call.data["repeat_days"]
                else:
                    record.pop("repeat_days", None)

            is_health = record.get("type") == "health_event"
            await _async_save_unlocked(hass, pet)

        if record_to_dismiss is not None:
            await dismiss_reminder(pet, record_to_dismiss)
        if is_health:
            await _async_check_pet_care_reminders(hass, pet, dt_util.now())

    async def delete_event(call: ServiceCall) -> None:
        pet = _get_pet(hass, call.data["pet_id"])
        record_to_dismiss: dict[str, Any] | None = None

        async with pet.lock:
            record = next((r for r in pet.records if r.get("id") == call.data["event_id"]), None)
            if record is None:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="event_not_found",
                )
            if record.get("type") == "health_event" and record.get("reminder_sent"):
                record_to_dismiss = dict(record)
            pet.records.remove(record)
            await _async_save_unlocked(hass, pet)

        if record_to_dismiss is not None:
            await dismiss_reminder(pet, record_to_dismiss)

    async def complete_care(call: ServiceCall) -> None:
        """Mark a care event as completed and schedule the next occurrence if recurring."""
        pet = _get_pet(hass, call.data["pet_id"])
        done = call.data.get("done_date")
        try:
            done_day = date.fromisoformat(str(done)[:10]) if done else dt_util.now().date()
        except ValueError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_date",
            ) from err

        record_to_dismiss: dict[str, Any] | None = None
        async with pet.lock:
            record = next((r for r in pet.records if r.get("id") == call.data["event_id"]), None)
            if record is None or record.get("type") != "health_event":
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="care_not_found",
                )
            if record.get("completed"):
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="care_already_completed",
                )
            if record.get("reminder_sent"):
                record_to_dismiss = dict(record)
            record["completed"] = True
            record["completed_at"] = done_day.isoformat()
            if call.data.get("note"):
                record["note"] = call.data["note"]
            repeat = record.get("repeat_days")
            if repeat:
                pet.records.append(
                    {
                        "id": uuid.uuid4().hex,
                        "type": "health_event",
                        "created_at": dt_util.now().isoformat(),
                        "category": record.get("category", "other"),
                        "title": record.get("title", "Care"),
                        "description": record.get("description", ""),
                        "due_date": (done_day + timedelta(days=int(repeat))).isoformat(),
                        "repeat_days": int(repeat),
                        "previous_id": record["id"],
                        "note": "",
                    }
                )
            await _async_save_unlocked(hass, pet)

        if record_to_dismiss is not None:
            await dismiss_reminder(pet, record_to_dismiss)
        await _async_check_pet_care_reminders(hass, pet, dt_util.now())

    async def update_profile(call: ServiceCall) -> None:
        pet = _get_pet(hass, call.data["pet_id"])
        entry = pet.entry
        updated = dict(entry.data)
        for key in ("name", "species", "breed", "birth_date", "weight_kg"):
            if key in call.data:
                updated[key] = call.data[key]
        if "photo" in call.data:
            www_dir = Path(hass.config.path("www", "pet_manager"))
            try:
                stored_photo, image_bytes = validate_photo_input(
                    call.data["photo"], www_dir, entry.data["pet_id"]
                )
            except PhotoValidationError as err:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key=err.translation_key,
                ) from err
            if image_bytes is not None:
                photo_path = (www_dir / f"{entry.data['pet_id']}.jpg").resolve()
                await hass.async_add_executor_job(_write_photo_file, photo_path, image_bytes)
            updated["photo"] = stored_photo
        hass.config_entries.async_update_entry(
            entry, data=updated, title=updated.get("name", entry.title)
        )

    async def delete_profile(call: ServiceCall) -> None:
        pet = _get_pet(hass, call.data["pet_id"])
        entry = pet.entry
        for record in list(pet.records):
            if record.get("type") == "health_event" and record.get("reminder_sent"):
                await dismiss_reminder(pet, record)
        photo = entry.data.get("photo", "")
        if photo == f"/local/pet_manager/{entry.data['pet_id']}.jpg":
            await hass.async_add_executor_job(
                _delete_photo_file, hass.config.path("www", "pet_manager"), entry.data["pet_id"]
            )
        _stop_walk_tracking(pet)
        await hass.config_entries.async_remove(entry.entry_id)
        await pet.store.async_remove()

    async def log_weight(call: ServiceCall) -> None:
        await add_record(call, "weight", "weight_kg")

    async def log_meal(call: ServiceCall) -> None:
        await add_record(call, "meal", "amount_g")

    async def log_water(call: ServiceCall) -> None:
        await add_record(call, "water", "amount_ml")

    async def add_health_event(call: ServiceCall) -> None:
        await add_record(call, "health_event")

    async def start_walk(call: ServiceCall) -> None:
        pet = _get_pet(hass, call.data["pet_id"])
        async with pet.lock:
            if pet.active_walk:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="walk_already_active",
                )
            pet.active_walk = {
                "started_at": dt_util.now().isoformat(),
                "events": [],
                "distance_m": 0,
                "track": [],
            }
            _start_walk_tracking(hass, pet)
            await _async_save_unlocked(hass, pet)

    async def log_potty(call: ServiceCall) -> None:
        pet = _get_pet(hass, call.data["pet_id"])
        async with pet.lock:
            if not pet.active_walk:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="no_active_walk",
                )

            options = pet.entry.options
            candidates = [options.get(CONF_WALK_LOCATION), options.get(CONF_TRACKER)]
            location: dict[str, Any] = {}
            if call.data.get("latitude") is not None and call.data.get("longitude") is not None:
                location = {
                    "latitude": float(call.data["latitude"]),
                    "longitude": float(call.data["longitude"]),
                    "location_entity": call.data.get("source", "device"),
                }
                if call.data.get("gps_accuracy") is not None:
                    location["gps_accuracy"] = float(call.data["gps_accuracy"])
                candidates = []
            for entity_id in dict.fromkeys(e for e in candidates if e):
                state = hass.states.get(entity_id)
                if not state:
                    continue
                lat = state.attributes.get("latitude")
                lon = state.attributes.get("longitude")
                if lat is not None and lon is not None:
                    location = {
                        "latitude": float(lat),
                        "longitude": float(lon),
                        "location_entity": entity_id,
                    }
                    break

            event = {
                "id": uuid.uuid4().hex,
                "type": call.data["potty_type"],
                "created_at": dt_util.now().isoformat(),
                "note": call.data.get("note", ""),
                **location,
            }
            pet.active_walk["events"].append(event)
            if location:
                add_track_point(
                    pet.active_walk,
                    location["latitude"],
                    location["longitude"],
                    location.get("gps_accuracy"),
                    recorded_at=dt_util.utcnow(),
                )
            await _async_save_unlocked(hass, pet)

    async def end_walk(call: ServiceCall) -> None:
        pet = _get_pet(hass, call.data["pet_id"])
        async with pet.lock:
            walk = pet.active_walk
            if not walk:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="no_active_walk",
                )
            ended = dt_util.now()
            ended_utc = dt_util.utcnow()
            started_utc = parse_datetime_utc(walk.get("started_at"))
            duration = max(0, int((ended_utc - started_utc).total_seconds())) if started_utc else 0
            events = walk["events"]
            _stop_walk_tracking(pet)
            pet.records.append(
                {
                    "id": uuid.uuid4().hex,
                    "type": "walk",
                    "created_at": ended.isoformat(),
                    "started_at": walk["started_at"],
                    "duration_seconds": duration,
                    "pee_count": sum(e["type"] == "pee" for e in events),
                    "poop_count": sum(e["type"] == "poop" for e in events),
                    "distance_m": round(walk.get("distance_m", 0)),
                    "track": downsample_track(walk.get("track", [])),
                    "events": events,
                    "note": call.data.get("note", ""),
                }
            )
            pet.active_walk = None
            await _async_save_unlocked(hass, pet)

    async def get_events(call: ServiceCall) -> dict[str, Any]:
        """Return pet journal entries from newest to oldest without GPS tracks."""
        pet = _get_pet(hass, call.data["pet_id"])
        kind = call.data.get("type")
        matching = [r for r in pet.records if kind is None or r.get("type") == kind]
        matching.sort(key=lambda r: str(r.get("created_at", "")), reverse=True)
        return {
            "total": len(matching),
            "events": [strip_track(r) for r in matching[: call.data["limit"]]],
        }

    async def get_walk_track(call: ServiceCall) -> dict[str, Any]:
        """Return GPS polyline and geolocated potty points for a walk."""
        pet = _get_pet(hass, call.data["pet_id"])
        event_id = call.data.get("event_id")
        walk: dict[str, Any] | None = None
        active = False

        if event_id in (None, "active"):
            if pet.active_walk:
                walk = pet.active_walk
                active = True
            elif event_id is None:
                walks = [r for r in pet.records if r.get("type") == "walk"]
                if walks:
                    walks.sort(key=lambda r: str(r.get("created_at", "")), reverse=True)
                    walk = walks[0]
        else:
            walk = next(
                (r for r in pet.records if r.get("type") == "walk" and r.get("id") == event_id),
                None,
            )

        if walk is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="walk_not_found",
            )

        potty_events = [
            {
                "id": e.get("id"),
                "type": e.get("type"),
                "created_at": e.get("created_at"),
                "latitude": e.get("latitude"),
                "longitude": e.get("longitude"),
                "note": e.get("note", ""),
            }
            for e in walk.get("events", [])
            if e.get("latitude") is not None and e.get("longitude") is not None
        ]
        return {
            "pet_id": call.data["pet_id"],
            "event_id": "active" if active else walk.get("id"),
            "active": active,
            "started_at": walk.get("started_at"),
            "created_at": walk.get("created_at"),
            "duration_seconds": walk.get("duration_seconds"),
            "distance_m": round(float(walk.get("distance_m") or 0), 1),
            "track": list(walk.get("track", [])),
            "potty_events": potty_events,
        }

    async def export_summary(call: ServiceCall) -> dict[str, Any]:
        """Generate a veterinary Markdown summary report for a pet."""
        pet = _get_pet(hass, call.data["pet_id"])
        days = int(call.data.get("days", 30))
        markdown = build_veterinary_summary(
            dict(pet.entry.data),
            list(pet.records),
            days=days,
            today=dt_util.now().date(),
        )
        return {
            "pet_id": call.data["pet_id"],
            "generated_at": dt_util.now().isoformat(),
            "markdown": markdown,
        }

    schemas = {
        "log_weight": vol.Schema(
            {
                vol.Required("pet_id"): cv.string,
                vol.Required("weight_kg"): vol.All(vol.Coerce(float), vol.Range(min=0, max=200)),
                vol.Optional("note", default=""): cv.string,
            }
        ),
        "log_meal": vol.Schema(
            {
                vol.Required("pet_id"): cv.string,
                vol.Required("amount_g"): vol.All(vol.Coerce(float), vol.Range(min=0)),
                vol.Optional("note", default=""): cv.string,
            }
        ),
        "log_water": vol.Schema(
            {
                vol.Required("pet_id"): cv.string,
                vol.Required("amount_ml"): vol.All(vol.Coerce(float), vol.Range(min=0)),
                vol.Optional("note", default=""): cv.string,
            }
        ),
        "add_health_event": vol.Schema(
            {
                vol.Required("pet_id"): cv.string,
                vol.Required("category"): cv.string,
                vol.Required("title"): cv.string,
                vol.Optional("description", default=""): cv.string,
                vol.Optional("due_date"): cv.string,
                vol.Optional("repeat_days"): vol.All(vol.Coerce(int), vol.Range(min=1, max=3650)),
                vol.Optional("note", default=""): cv.string,
            }
        ),
        "complete_care": vol.Schema(
            {
                vol.Required("pet_id"): cv.string,
                vol.Required("event_id"): cv.string,
                vol.Optional("done_date"): cv.string,
                vol.Optional("note"): cv.string,
            }
        ),
        "start_walk": vol.Schema({vol.Required("pet_id"): cv.string}),
        "log_potty": vol.Schema(
            {
                vol.Required("pet_id"): cv.string,
                vol.Required("potty_type"): vol.In(["pee", "poop"]),
                vol.Optional("note", default=""): cv.string,
                vol.Inclusive("latitude", "coordinates"): cv.latitude,
                vol.Inclusive("longitude", "coordinates"): cv.longitude,
                vol.Optional("gps_accuracy"): vol.All(vol.Coerce(float), vol.Range(min=0)),
                vol.Optional("source"): cv.string,
            }
        ),
        "end_walk": vol.Schema(
            {
                vol.Required("pet_id"): cv.string,
                vol.Optional("note", default=""): cv.string,
            }
        ),
        "edit_event": vol.Schema(
            {
                vol.Required("pet_id"): cv.string,
                vol.Required("event_id"): cv.string,
                vol.Optional("title"): cv.string,
                vol.Optional("description"): cv.string,
                vol.Optional("category"): cv.string,
                vol.Optional("due_date"): cv.string,
                vol.Optional("note"): cv.string,
                vol.Optional("value"): vol.All(vol.Coerce(float), vol.Range(min=0)),
                vol.Optional("repeat_days"): vol.All(vol.Coerce(int), vol.Range(min=0, max=3650)),
            }
        ),
        "delete_event": vol.Schema(
            {
                vol.Required("pet_id"): cv.string,
                vol.Required("event_id"): cv.string,
            }
        ),
        "delete_profile": vol.Schema(
            {
                vol.Required("pet_id"): cv.string,
            }
        ),
        "update_profile": vol.Schema(
            {
                vol.Required("pet_id"): cv.string,
                vol.Optional("name"): cv.string,
                vol.Optional("species"): vol.In(["dog", "cat", "other"]),
                vol.Optional("breed"): cv.string,
                vol.Optional("birth_date"): cv.string,
                vol.Optional("weight_kg"): vol.All(vol.Coerce(float), vol.Range(min=0, max=200)),
                vol.Optional("photo"): cv.string,
            }
        ),
    }
    handlers = {
        "log_weight": log_weight,
        "log_meal": log_meal,
        "log_water": log_water,
        "add_health_event": add_health_event,
        "complete_care": complete_care,
        "start_walk": start_walk,
        "log_potty": log_potty,
        "end_walk": end_walk,
        "edit_event": edit_event,
        "delete_event": delete_event,
        "update_profile": update_profile,
        "delete_profile": delete_profile,
    }
    for name, handler in handlers.items():
        hass.services.async_register(DOMAIN, name, handler, schema=schemas[name])

    hass.services.async_register(
        DOMAIN,
        "get_events",
        get_events,
        schema=vol.Schema(
            {
                vol.Required("pet_id"): cv.string,
                vol.Optional("type"): vol.In(["weight", "meal", "water", "health_event", "walk"]),
                vol.Optional("limit", default=50): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=1000)
                ),
            }
        ),
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        "get_walk_track",
        get_walk_track,
        schema=vol.Schema(
            {
                vol.Required("pet_id"): cv.string,
                vol.Optional("event_id"): cv.string,
            }
        ),
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        "export_summary",
        export_summary,
        schema=vol.Schema(
            {
                vol.Required("pet_id"): cv.string,
                vol.Optional("days", default=30): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=3650)
                ),
            }
        ),
        supports_response=SupportsResponse.ONLY,
    )
