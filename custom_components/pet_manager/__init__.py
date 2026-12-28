"""Pet Manager custom integration for Home Assistant."""

from __future__ import annotations

import contextlib
from datetime import UTC, date, datetime, timedelta
import json
import logging
from pathlib import Path
import shutil
from typing import Any
import uuid

import voluptuous as vol

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import (
    Event,
    EventStateChangedData,
    HomeAssistant,
    ServiceCall,
    State,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.helpers.storage import Store
from homeassistant.helpers.sun import is_up
from homeassistant.util import dt as dt_util

from .const import (
    CONF_CARE_NOTIFY_SERVICE,
    CONF_TRACKER,
    CONF_TRACKER_BATTERY,
    CONF_TRACTIVE_DEVICE,
    CONF_TRACTIVE_LIGHT,
    CONF_TRACTIVE_LIVE,
    CONF_WALK_LOCATION,
    DOMAIN,
    PHOTOS_DIR,
    PLATFORMS,
    SIGNAL_UPDATE,
    STORAGE_VERSION,
)
from .helpers import (
    PhotoValidationError,
    add_pet_point,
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
from .tractive import (
    COLLAR_CONTROLS,
    TRACTIVE_PLUS,
    async_collar_states,
    async_collar_switch,
    async_linked_options,
    async_tractive_entities,
)

__all__ = [
    "PetManagerConfigEntry",
    "PetRuntimeData",
    "add_track_point",
    "async_remove_entry",
    "async_setup",
    "async_setup_entry",
    "async_unload_entry",
    "downsample_track",
    "haversine_m",
]

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

TRACK_SAVE_DELAY_S = 10.0
# While a phone sends its own positions, the collar no longer draws the walk.
PHONE_PRIORITY = timedelta(minutes=3)
# Tractive Plus polls every 2 minutes: refresh it more often during a walk.
COLLAR_REFRESH = timedelta(seconds=30)
# The pet must be this far outside a zone before its light goes off: GPS positions wobble.
ZONE_EXIT_MARGIN_M = 25

SERVICES = (
    "log_weight",
    "log_meal",
    "log_water",
    "add_health_event",
    "complete_care",
    "start_walk",
    "add_walk_points",
    "log_potty",
    "end_walk",
    "set_collar",
    "edit_event",
    "delete_event",
    "update_profile",
    "delete_profile",
    "get_events",
    "get_walk_track",
    "get_map",
    "export_summary",
)


def _read_manifest_version() -> str:
    manifest_path = Path(__file__).parent / "manifest.json"
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        return str(data.get("version", "0.14.1"))
    except (OSError, ValueError):
        return "0.14.1"


def _resolve_photo_path(photos_path: str, pet_id: str) -> Path:
    """Resolve and confine `<photos_path>/<pet_id>.jpg` (runs in the executor)."""
    photos_dir = Path(photos_path).resolve()
    photo_path = (photos_dir / f"{pet_id}.jpg").resolve()
    if not photo_path.is_relative_to(photos_dir):
        raise PhotoValidationError("invalid_photo_path", "Target photo path escapes photos dir.")
    return photo_path


def _delete_photo_file(photos_path: str, pet_id: str) -> None:
    """Delete a pet photo from disk (runs in the executor)."""
    try:
        photo_path = _resolve_photo_path(photos_path, pet_id)
    except PhotoValidationError:
        return
    photo_path.unlink(missing_ok=True)


def _write_photo_file(photos_path: str, pet_id: str, image_bytes: bytes) -> None:
    """Write a private pet photo to disk (runs in the executor)."""
    photo_path = _resolve_photo_path(photos_path, pet_id)
    photo_path.parent.mkdir(parents=True, exist_ok=True)
    photo_path.write_bytes(image_bytes)


def _prepare_pet_photo(legacy_www_path: str, photos_path: str, pet_id: str) -> datetime | None:
    """Migrate any legacy public www photo to private storage and return mtime (runs in executor)."""
    try:
        dest_path = _resolve_photo_path(photos_path, pet_id)
    except PhotoValidationError:
        return None

    try:
        legacy_path = _resolve_photo_path(legacy_www_path, pet_id)
    except PhotoValidationError:
        legacy_path = None

    if legacy_path is not None and legacy_path.is_file():
        if not dest_path.is_file():
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(legacy_path), str(dest_path))
        else:
            legacy_path.unlink(missing_ok=True)
        with contextlib.suppress(OSError):
            legacy_path.parent.rmdir()

    if dest_path.is_file():
        return datetime.fromtimestamp(dest_path.stat().st_mtime, tz=UTC)
    return None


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


def _location_entity(hass: HomeAssistant, pet: PetRuntimeData) -> str | None:
    options = async_linked_options(hass, pet.entry)
    return options.get(CONF_WALK_LOCATION) or options.get(CONF_TRACKER)


def _pet_entity(hass: HomeAssistant, pet: PetRuntimeData) -> str | None:
    """Collar worn by the pet, as opposed to the phone of the walker."""
    return async_linked_options(hass, pet.entry).get(CONF_TRACKER)


def _coordinates(state: State | None) -> tuple[float, float, float | None] | None:
    """Return (latitude, longitude, accuracy) of a tracker state."""
    if state is None:
        return None
    lat = state.attributes.get("latitude")
    lon = state.attributes.get("longitude")
    if lat is None or lon is None:
        return None
    accuracy = state.attributes.get("gps_accuracy")
    return float(lat), float(lon), float(accuracy) if accuracy is not None else None


def _phone_is_tracking(walk: dict[str, Any]) -> bool:
    last = parse_datetime_utc(walk.get("_phone_at"))
    return last is not None and dt_util.utcnow() - last < PHONE_PRIORITY


def _stop_walk_tracking(pet: PetRuntimeData) -> None:
    if pet.track_unsub is not None:
        pet.track_unsub()
        pet.track_unsub = None
    if pet.refresh_unsub is not None:
        pet.refresh_unsub()
        pet.refresh_unsub = None


def _start_walk_tracking(hass: HomeAssistant, pet: PetRuntimeData) -> None:
    """Track the configured location and collar entities during an active walk."""
    _stop_walk_tracking(pet)
    if not pet.active_walk:
        return
    walk_entity = _location_entity(hass, pet)
    pet_entity = _pet_entity(hass, pet)
    entities = list(dict.fromkeys(e for e in (walk_entity, pet_entity) if e))
    if not entities:
        return

    def _add(entity_id: str, state: State | None) -> bool:
        walk = pet.active_walk
        position = _coordinates(state)
        if walk is None or position is None:
            return False
        changed = False
        if entity_id == pet_entity:
            changed = add_pet_point(walk, *position)
        if entity_id == walk_entity and not _phone_is_tracking(walk):
            changed = add_track_point(walk, *position, recorded_at=dt_util.utcnow()) or changed
        return changed

    for entity_id in entities:
        _add(entity_id, hass.states.get(entity_id))
    _update_walk_light(hass, pet)

    async def _changed(event: Event[EventStateChangedData]) -> None:
        async with pet.lock:
            changed = _add(event.data["entity_id"], event.data["new_state"])
            if _update_walk_light(hass, pet) or changed:
                _schedule_delayed_save_unlocked(hass, pet)

    pet.track_unsub = async_track_state_change_event(hass, entities, _changed)

    registered = er.async_get(hass).async_get(pet_entity) if pet_entity else None
    if registered is not None and registered.platform == TRACTIVE_PLUS:

        async def _refresh(_now: datetime) -> None:
            await hass.services.async_call(
                "homeassistant", "update_entity", {"entity_id": pet_entity}, blocking=False
            )

        pet.refresh_unsub = async_track_time_interval(
            hass, _refresh, COLLAR_REFRESH, cancel_on_shutdown=True
        )


async def _async_switch_collar(hass: HomeAssistant, entity_id: str, enabled: bool) -> None:
    """Switch a control of the collar. A Tractive outage must never block a walk."""
    try:
        await hass.services.async_call(
            "switch",
            "turn_on" if enabled else "turn_off",
            {"entity_id": entity_id},
            blocking=True,
        )
    except Exception as err:
        _LOGGER.warning("Collar control %s could not be changed: %s", entity_id, err)


def _in_known_zone(hass: HomeAssistant, pet: PetRuntimeData, inside: bool) -> bool:
    """Tell if the collar is in a Home Assistant zone other than home."""
    position = _coordinates(hass.states.get(_pet_entity(hass, pet) or ""))
    if position is None:
        return False
    found = False
    for zone in _map_zones(hass):
        gap = haversine_m(position[0], position[1], zone["latitude"], zone["longitude"])
        if zone["home"] and gap <= zone["radius"]:
            return False
        if not zone["home"] and gap <= zone["radius"] + (ZONE_EXIT_MARGIN_M if inside else 0):
            found = True
    return found


def _update_walk_light(hass: HomeAssistant, pet: PetRuntimeData) -> bool:
    """Light the collar at night while the pet walks in a known zone. Return True if changed.

    Only a light turned on here is turned off here, and only entering or leaving counts:
    a light switched by hand in the meantime is left alone.
    """
    walk = pet.active_walk
    options = pet.entry.options
    if walk is None or not options.get(CONF_TRACTIVE_LIGHT, True):
        return False
    device_id = options.get(CONF_TRACTIVE_DEVICE)
    if not device_id:
        return False
    inside = bool(walk.get("_light_zone"))
    wanted = not is_up(hass) and _in_known_zone(hass, pet, inside)
    if wanted == inside:
        return False
    if wanted:
        entity_id = async_collar_switch(hass, device_id, "led")
        if entity_id is None:
            return False  # collar out of reach: try again at its next position
        if not async_collar_states(hass, device_id).get("led"):
            walk["_light_switch"] = entity_id
            hass.async_create_task(_async_switch_collar(hass, entity_id, True))
    elif lit := walk.pop("_light_switch", None):
        hass.async_create_task(_async_switch_collar(hass, lit, False))
    walk["_light_zone"] = wanted
    return True


def _live_switch_to_enable(hass: HomeAssistant, pet: PetRuntimeData) -> str | None:
    """Return the live switch to turn on for a walk, unless it is already on."""
    options = pet.entry.options
    if not options.get(CONF_TRACTIVE_LIVE, True):
        return None
    entity_id = async_tractive_entities(hass, options.get(CONF_TRACTIVE_DEVICE)).get("live")
    state = hass.states.get(entity_id) if entity_id else None
    if state is None or state.state in ("on", STATE_UNAVAILABLE):
        return None
    return entity_id


def _pet_position(hass: HomeAssistant, pet: PetRuntimeData) -> dict[str, Any] | None:
    """Last known position of the collar, for the live map."""
    options = async_linked_options(hass, pet.entry)
    state = hass.states.get(options.get(CONF_TRACKER) or "")
    position = _coordinates(state)
    if state is None or position is None:
        return None
    battery = hass.states.get(options.get(CONF_TRACKER_BATTERY) or "")
    return {
        "latitude": position[0],
        "longitude": position[1],
        "gps_accuracy": position[2],
        "updated_at": state.last_updated.isoformat(),
        "battery": battery.state
        if battery is not None and battery.state not in (STATE_UNKNOWN, STATE_UNAVAILABLE)
        else None,
    }


def _collar_controls(hass: HomeAssistant, pet: PetRuntimeData) -> dict[str, bool | None]:
    """Buzzer, led and live tracking of the linked collar, for the app buttons."""
    return async_collar_states(hass, pet.entry.options.get(CONF_TRACTIVE_DEVICE))


def _map_zones(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Home Assistant zones, for the map."""
    zones = []
    for state in hass.states.async_all("zone"):
        position = _coordinates(state)
        if position is None:
            continue
        zones.append(
            {
                "name": state.name,
                "latitude": position[0],
                "longitude": position[1],
                "radius": float(state.attributes.get("radius") or 0),
                "home": state.entity_id == "zone.home",
            }
        )
    return zones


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

    photo_updated = await hass.async_add_executor_job(
        _prepare_pet_photo,
        hass.config.path("www", DOMAIN),
        hass.config.path(PHOTOS_DIR),
        pet_id,
    )
    if entry.data.get("photo") == f"/local/pet_manager/{pet_id}.jpg":
        cleaned_data = {k: v for k, v in entry.data.items() if k != "photo"}
        hass.config_entries.async_update_entry(entry, data=cleaned_data)

    pet = PetRuntimeData(
        entry=entry,
        store=store,
        records=records,
        active_walk=saved.get("active_walk"),
        photo_updated=photo_updated,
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


async def async_remove_entry(hass: HomeAssistant, entry: PetManagerConfigEntry) -> None:
    """Clean up private photo and storage when a pet config entry is removed."""
    pet_id = entry.data.get("pet_id")
    if not pet_id:
        return
    await hass.async_add_executor_job(_delete_photo_file, hass.config.path(PHOTOS_DIR), pet_id)
    store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, f"{DOMAIN}_{pet_id}")
    await store.async_remove()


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
        pet_id = entry.data["pet_id"]
        updated = dict(entry.data)
        for key in ("name", "species", "breed", "birth_date", "weight_kg"):
            if key in call.data:
                updated[key] = call.data[key]
        photo_changed = False
        if "photo" in call.data:
            try:
                stored_photo, image_bytes = validate_photo_input(call.data["photo"], pet_id)
            except PhotoValidationError as err:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key=err.translation_key,
                ) from err
            photos_path = hass.config.path(PHOTOS_DIR)
            if image_bytes is not None:
                try:
                    await hass.async_add_executor_job(
                        _write_photo_file, photos_path, pet_id, image_bytes
                    )
                except PhotoValidationError as err:
                    raise ServiceValidationError(
                        translation_domain=DOMAIN,
                        translation_key=err.translation_key,
                    ) from err
                updated.pop("photo", None)
                pet.photo_updated = dt_util.utcnow()
            else:
                await hass.async_add_executor_job(_delete_photo_file, photos_path, pet_id)
                pet.photo_updated = None
                if stored_photo:
                    updated["photo"] = stored_photo
                else:
                    updated.pop("photo", None)
            photo_changed = True
        hass.config_entries.async_update_entry(
            entry, data=updated, title=updated.get("name", entry.title)
        )
        if photo_changed:
            async_dispatcher_send(hass, f"{SIGNAL_UPDATE}_{pet_id}")

    async def delete_profile(call: ServiceCall) -> None:
        pet = _get_pet(hass, call.data["pet_id"])
        entry = pet.entry
        for record in list(pet.records):
            if record.get("type") == "health_event" and record.get("reminder_sent"):
                await dismiss_reminder(pet, record)
        _stop_walk_tracking(pet)
        await hass.config_entries.async_remove(entry.entry_id)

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
            live = _live_switch_to_enable(hass, pet)
            if live:
                pet.active_walk["_live_switch"] = live
            await _async_save_unlocked(hass, pet)
        if live:
            hass.async_create_task(_async_switch_collar(hass, live, True))

    async def add_walk_points(call: ServiceCall) -> None:
        """Add positions recorded by a phone to the active walk, in the order they were taken."""
        pet = _get_pet(hass, call.data["pet_id"])
        async with pet.lock:
            walk = pet.active_walk
            if not walk:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="no_active_walk",
                )
            if "_phone_at" not in walk and len(walk.get("track", [])) < 2:
                # The collar may still report an old position: the phone knows where the walk starts.
                walk["track"] = []
                walk["distance_m"] = 0
                walk.pop("_last_point_at", None)
            now = dt_util.utcnow()
            walk["_phone_at"] = now.isoformat()
            points = [
                (min(dt_util.as_utc(p["recorded_at"]) if "recorded_at" in p else now, now), p)
                for p in call.data["points"]
            ]
            for recorded_at, point in sorted(points, key=lambda item: item[0]):
                last = parse_datetime_utc(walk.get("_last_point_at"))
                if last is not None and recorded_at < last:
                    continue  # already covered, for example by a geolocated potty stop
                add_track_point(
                    walk,
                    point["latitude"],
                    point["longitude"],
                    point.get("gps_accuracy"),
                    recorded_at=recorded_at,
                )
            _schedule_delayed_save_unlocked(hass, pet)

    async def log_potty(call: ServiceCall) -> None:
        pet = _get_pet(hass, call.data["pet_id"])
        async with pet.lock:
            if not pet.active_walk:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="no_active_walk",
                )

            options = async_linked_options(hass, pet.entry)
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
                    "pet_track": downsample_track(walk.get("pet_track", [])),
                    "events": events,
                    "note": call.data.get("note", ""),
                }
            )
            pet.active_walk = None
            await _async_save_unlocked(hass, pet)
        if walk.get("_live_switch"):
            hass.async_create_task(_async_switch_collar(hass, walk["_live_switch"], False))
        if walk.get("_light_switch"):
            hass.async_create_task(_async_switch_collar(hass, walk["_light_switch"], False))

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

    async def set_collar(call: ServiceCall) -> None:
        """Turn the buzzer, the led or the live tracking of the linked collar on or off."""
        pet = _get_pet(hass, call.data["pet_id"])
        device_id = pet.entry.options.get(CONF_TRACTIVE_DEVICE)
        wanted: dict[str, bool] = {}
        for control in COLLAR_CONTROLS:
            if control not in call.data:
                continue
            entity_id = async_collar_switch(hass, device_id, control)
            if entity_id is None:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="collar_unavailable",
                )
            wanted[entity_id] = call.data[control]
        if "led" in call.data and pet.active_walk:
            pet.active_walk.pop("_light_switch", None)  # switched by hand: no longer automatic
        for entity_id, enabled in wanted.items():
            await hass.services.async_call(
                "switch",
                "turn_on" if enabled else "turn_off",
                {"entity_id": entity_id},
                blocking=True,
                context=call.context,
            )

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
            "pet_track": list(walk.get("pet_track", [])),
            "pet_position": _pet_position(hass, pet) if active else None,
            "collar": _collar_controls(hass, pet) if active else {},
            "potty_events": potty_events,
        }

    async def get_map(call: ServiceCall) -> dict[str, Any]:
        """Return the last collar position of every pet and the zones, walk or not."""
        return {
            "pets": [
                {
                    "pet_id": entry.data["pet_id"],
                    "position": _pet_position(hass, entry.runtime_data),
                    "collar": _collar_controls(hass, entry.runtime_data),
                }
                for entry in hass.config_entries.async_loaded_entries(DOMAIN)
            ],
            "zones": _map_zones(hass),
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
        "add_walk_points": vol.Schema(
            {
                vol.Required("pet_id"): cv.string,
                vol.Required("points"): vol.All(
                    cv.ensure_list,
                    vol.Length(min=1, max=2000),
                    [
                        vol.Schema(
                            {
                                vol.Required("latitude"): cv.latitude,
                                vol.Required("longitude"): cv.longitude,
                                vol.Optional("gps_accuracy"): vol.All(
                                    vol.Coerce(float), vol.Range(min=0)
                                ),
                                vol.Optional("recorded_at"): cv.datetime,
                            }
                        )
                    ],
                ),
            }
        ),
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
        "set_collar": vol.All(
            vol.Schema(
                {
                    vol.Required("pet_id"): cv.string,
                    **{vol.Optional(control): cv.boolean for control in COLLAR_CONTROLS},
                }
            ),
            cv.has_at_least_one_key(*COLLAR_CONTROLS),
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
        "add_walk_points": add_walk_points,
        "log_potty": log_potty,
        "end_walk": end_walk,
        "set_collar": set_collar,
        "edit_event": edit_event,
        "delete_event": delete_event,
    }
    for name, handler in handlers.items():
        hass.services.async_register(DOMAIN, name, handler, schema=schemas[name])

    admin_handlers = {
        "update_profile": update_profile,
        "delete_profile": delete_profile,
    }
    for name, handler in admin_handlers.items():
        async_register_admin_service(hass, DOMAIN, name, handler, schema=schemas[name])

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
        "get_map",
        get_map,
        schema=vol.Schema({}),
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
