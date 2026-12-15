from __future__ import annotations

import base64
import binascii
import logging
import uuid
from pathlib import Path

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util import dt as dt_util

from .const import DOMAIN, PLATFORMS, SIGNAL_UPDATE, STORAGE_VERSION, CONF_CARE_NOTIFY_SERVICE

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    hass.data.setdefault(DOMAIN, {"pets": {}, "services_registered": False})
    card_path = Path(__file__).parent / "www" / "pet-manager-card.js"
    if card_path.is_file() and hass.http is not None:
        await hass.http.async_register_static_paths([
            StaticPathConfig("/pet_manager/pet-manager-card.js", str(card_path), False)
        ])
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    data = hass.data.setdefault(DOMAIN, {"pets": {}, "services_registered": False})
    pet_id = entry.data["pet_id"]
    store = Store(hass, STORAGE_VERSION, f"{DOMAIN}_{pet_id}")
    saved = await store.async_load() or {"records": [], "active_walk": None}
    records = saved.get("records", [])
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
        records.append({
            "id": uuid.uuid4().hex,
            "type": "weight",
            "value": float(initial_weight),
            "unit": "kg",
            "note": "Poids initial du profil",
            "created_at": dt_util.now().isoformat(),
        })
        saved["records"] = records
        await store.async_save(saved)

    pet = {
        "entry": entry,
        "store": store,
        "records": records,
        "active_walk": saved.get("active_walk"),
    }
    data["pets"][pet_id] = pet

    if not data["services_registered"]:
        _register_services(hass)
        data["services_registered"] = True
        data["reminder_unsub"] = async_track_time_change(
            hass, lambda now: hass.async_create_task(_async_check_care_reminders(hass, now)),
            hour=8, minute=0, second=0
        )
    hass.async_create_task(_async_check_care_reminders(hass, dt_util.now()))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data[DOMAIN]["pets"].pop(entry.data["pet_id"], None)
        if not hass.data[DOMAIN]["pets"] and hass.data[DOMAIN]["services_registered"]:
            for name in (
                "log_weight", "log_meal", "log_water", "add_health_event",
                "start_walk", "log_potty", "end_walk", "edit_event",
                "delete_event", "update_profile", "delete_profile",
            ):
                hass.services.async_remove(DOMAIN, name)
            hass.data[DOMAIN]["services_registered"] = False
            if unsubscribe := hass.data[DOMAIN].pop("reminder_unsub", None):
                unsubscribe()
    return unloaded



async def _async_check_care_reminders(hass: HomeAssistant, now) -> None:
    """Create one persistent notification when a scheduled care event is due."""
    from datetime import date

    for pet in list(hass.data[DOMAIN]["pets"].values()):
        changed = False
        for record in pet["records"]:
            due = record.get("due_date")
            if record.get("type") != "health_event" or not due or record.get("reminder_sent"):
                continue
            try:
                due_date = date.fromisoformat(str(due)[:10])
            except ValueError:
                continue
            if due_date > now.date() or (
                due_date == now.date() and (now.hour, now.minute) < (8, 0)
            ):
                continue
            animal = pet["entry"].data.get("name", "Animal")
            title = record.get("title", "Soin à effectuer")
            notification_title = f"Pet Manager · {animal}"
            notification_message = f"{title} — échéance : {due_date.isoformat()}."
            await hass.services.async_call(
                "persistent_notification", "create",
                {
                    "title": notification_title,
                    "message": notification_message,
                    "notification_id": f"pet_manager_{pet['entry'].data['pet_id']}_{record['id']}",
                }, blocking=True,
            )
            notify_service = pet["entry"].options.get(CONF_CARE_NOTIFY_SERVICE)
            if notify_service and "." in notify_service:
                notify_domain, notify_name = notify_service.split(".", 1)
                if hass.services.has_service(notify_domain, notify_name):
                    try:
                        await hass.services.async_call(
                            notify_domain, notify_name,
                            {"title": notification_title, "message": notification_message},
                            blocking=True,
                        )
                    except HomeAssistantError:
                        _LOGGER.exception("Unable to send Pet Manager reminder via %s", notify_service)
            record["reminder_sent"] = True
            changed = True
        if changed:
            await pet["store"].async_save({
                "records": pet["records"], "active_walk": pet["active_walk"]
            })
            async_dispatcher_send(
                hass, f"{SIGNAL_UPDATE}_{pet['entry'].data['pet_id']}"
            )


def _register_services(hass: HomeAssistant) -> None:
    def get_pet(call: ServiceCall):
        pet = hass.data[DOMAIN]["pets"].get(call.data["pet_id"])
        if pet is None:
            raise vol.Invalid(f"Animal inconnu : {call.data['pet_id']}")
        return pet

    async def save(pet) -> None:
        await pet["store"].async_save({
            "records": pet["records"],
            "active_walk": pet["active_walk"],
        })
        async_dispatcher_send(
            hass, f"{SIGNAL_UPDATE}_{pet['entry'].data['pet_id']}"
        )

    async def add_record(call: ServiceCall, kind: str, value_key: str | None = None):
        pet = get_pet(call)
        record = {
            "id": uuid.uuid4().hex,
            "type": kind,
            "created_at": dt_util.now().isoformat(),
            "note": call.data.get("note", ""),
        }
        if value_key:
            record["value"] = call.data[value_key]
            record["unit"] = {"weight": "kg", "meal": "g", "water": "ml"}[kind]
        for key in ("category", "title", "description", "due_date"):
            if key in call.data:
                record[key] = call.data[key]
        pet["records"].append(record)
        await save(pet)
        if kind == "health_event":
            await _async_check_care_reminders(hass, dt_util.now())

    async def edit_event(call: ServiceCall):
        pet = get_pet(call)
        record = next((r for r in pet["records"] if r.get("id") == call.data["event_id"]), None)
        if record is None:
            raise vol.Invalid("Événement introuvable.")
        reminder_changed = any(
            key in call.data and call.data[key] != record.get(key)
            for key in ("title", "due_date")
        )
        if reminder_changed and record.get("reminder_sent"):
            await hass.services.async_call(
                "persistent_notification", "dismiss",
                {"notification_id": f"pet_manager_{pet['entry'].data['pet_id']}_{record['id']}"},
                blocking=True,
            )
        if reminder_changed:
            record.pop("reminder_sent", None)
        for key in ("title", "description", "category", "due_date", "note", "value"):
            if key in call.data:
                record[key] = call.data[key]
        await save(pet)
        if record.get("type") == "health_event":
            await _async_check_care_reminders(hass, dt_util.now())

    async def delete_event(call: ServiceCall):
        pet = get_pet(call)
        record = next((r for r in pet["records"] if r.get("id") == call.data["event_id"]), None)
        if record is None:
            raise vol.Invalid("Événement introuvable.")
        if record.get("type") == "health_event" and record.get("reminder_sent"):
            await hass.services.async_call(
                "persistent_notification", "dismiss",
                {"notification_id": f"pet_manager_{pet['entry'].data['pet_id']}_{record['id']}"},
                blocking=True,
            )
        pet["records"].remove(record)
        await save(pet)

    async def update_profile(call: ServiceCall):
        pet = get_pet(call)
        entry = pet["entry"]
        updated = dict(entry.data)
        for key in ("name", "species", "breed", "birth_date", "weight_kg"):
            if key in call.data:
                updated[key] = call.data[key]
        if "photo" in call.data:
            photo = call.data["photo"]
            if photo.startswith("data:image/jpeg;base64,"):
                try:
                    image_bytes = base64.b64decode(photo.split(",", 1)[1], validate=True)
                except (ValueError, binascii.Error) as err:
                    raise vol.Invalid("Photo JPEG invalide.") from err
                if len(image_bytes) > 2 * 1024 * 1024:
                    raise vol.Invalid("La photo compressée dépasse 2 Mo.")
                photo_path = Path(hass.config.path("www", "pet_manager", f"{entry.data['pet_id']}.jpg"))
                await hass.async_add_executor_job(
                    lambda: photo_path.parent.mkdir(parents=True, exist_ok=True)
                )
                await hass.async_add_executor_job(photo_path.write_bytes, image_bytes)
                updated["photo"] = f"/local/pet_manager/{entry.data['pet_id']}.jpg"
            else:
                updated["photo"] = photo
        hass.config_entries.async_update_entry(entry, data=updated, title=updated.get("name", entry.title))

    async def delete_profile(call: ServiceCall):
        pet = get_pet(call)
        entry = pet["entry"]
        for record in pet["records"]:
            if record.get("type") == "health_event" and record.get("reminder_sent"):
                await hass.services.async_call(
                    "persistent_notification", "dismiss",
                    {"notification_id": f"pet_manager_{entry.data['pet_id']}_{record['id']}"},
                    blocking=True,
                )
        photo = entry.data.get("photo", "")
        if photo == f"/local/pet_manager/{entry.data['pet_id']}.jpg":
            photo_path = Path(hass.config.path("www", "pet_manager", f"{entry.data['pet_id']}.jpg"))
            await hass.async_add_executor_job(lambda: photo_path.unlink(missing_ok=True))
        await hass.config_entries.async_remove(entry.entry_id)
        await pet["store"].async_remove()

    async def log_weight(call: ServiceCall):
        await add_record(call, "weight", "weight_kg")

    async def log_meal(call: ServiceCall):
        await add_record(call, "meal", "amount_g")

    async def log_water(call: ServiceCall):
        await add_record(call, "water", "amount_ml")

    async def add_health_event(call: ServiceCall):
        await add_record(call, "health_event")

    async def start_walk(call: ServiceCall):
        pet = get_pet(call)
        if pet["active_walk"]:
            raise vol.Invalid("Une promenade est déjà en cours.")
        pet["active_walk"] = {
            "started_at": dt_util.now().isoformat(),
            "events": [],
        }
        await save(pet)

    async def log_potty(call: ServiceCall):
        pet = get_pet(call)
        if not pet["active_walk"]:
            raise vol.Invalid("Démarre une promenade avant d'enregistrer un besoin.")

        options = pet["entry"].options
        candidates = [options.get("walk_location"), options.get("tracker")]
        location = {}
        if call.data.get("latitude") is not None and call.data.get("longitude") is not None:
            # Position envoyée directement par l'appareil (ex. application Android).
            location = {
                "latitude": float(call.data["latitude"]),
                "longitude": float(call.data["longitude"]),
                "location_entity": call.data.get("source", "appareil"),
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
        pet["active_walk"]["events"].append(event)
        await save(pet)

    async def end_walk(call: ServiceCall):
        pet = get_pet(call)
        walk = pet["active_walk"]
        if not walk:
            raise vol.Invalid("Aucune promenade active à terminer.")
        ended = dt_util.now()
        started = dt_util.parse_datetime(walk["started_at"])
        duration = max(0, int((ended - started).total_seconds())) if started else 0
        events = walk["events"]
        pet["records"].append({
            "id": uuid.uuid4().hex,
            "type": "walk",
            "created_at": ended.isoformat(),
            "started_at": walk["started_at"],
            "duration_seconds": duration,
            "pee_count": sum(e["type"] == "pee" for e in events),
            "poop_count": sum(e["type"] == "poop" for e in events),
            "events": events,
            "note": call.data.get("note", ""),
        })
        pet["active_walk"] = None
        await save(pet)

    schemas = {
        "log_weight": vol.Schema({
            vol.Required("pet_id"): cv.string,
            vol.Required("weight_kg"): vol.All(vol.Coerce(float), vol.Range(min=0, max=200)),
            vol.Optional("note", default=""): cv.string,
        }),
        "log_meal": vol.Schema({
            vol.Required("pet_id"): cv.string,
            vol.Required("amount_g"): vol.All(vol.Coerce(float), vol.Range(min=0)),
            vol.Optional("note", default=""): cv.string,
        }),
        "log_water": vol.Schema({
            vol.Required("pet_id"): cv.string,
            vol.Required("amount_ml"): vol.All(vol.Coerce(float), vol.Range(min=0)),
            vol.Optional("note", default=""): cv.string,
        }),
        "add_health_event": vol.Schema({
            vol.Required("pet_id"): cv.string,
            vol.Required("category"): cv.string,
            vol.Required("title"): cv.string,
            vol.Optional("description", default=""): cv.string,
            vol.Optional("due_date"): cv.string,
            vol.Optional("note", default=""): cv.string,
        }),
        "start_walk": vol.Schema({vol.Required("pet_id"): cv.string}),
        "log_potty": vol.Schema({
            vol.Required("pet_id"): cv.string,
            vol.Required("potty_type"): vol.In(["pee", "poop"]),
            vol.Optional("note", default=""): cv.string,
            vol.Inclusive("latitude", "coordinates"): cv.latitude,
            vol.Inclusive("longitude", "coordinates"): cv.longitude,
            vol.Optional("gps_accuracy"): vol.All(vol.Coerce(float), vol.Range(min=0)),
            vol.Optional("source"): cv.string,
        }),
        "end_walk": vol.Schema({
            vol.Required("pet_id"): cv.string,
            vol.Optional("note", default=""): cv.string,
        }),
        "edit_event": vol.Schema({
            vol.Required("pet_id"): cv.string,
            vol.Required("event_id"): cv.string,
            vol.Optional("title"): cv.string,
            vol.Optional("description"): cv.string,
            vol.Optional("category"): cv.string,
            vol.Optional("due_date"): cv.string,
            vol.Optional("note"): cv.string,
            vol.Optional("value"): vol.All(vol.Coerce(float), vol.Range(min=0)),
        }),
        "delete_event": vol.Schema({
            vol.Required("pet_id"): cv.string,
            vol.Required("event_id"): cv.string,
        }),
        "delete_profile": vol.Schema({
            vol.Required("pet_id"): cv.string,
        }),
        "update_profile": vol.Schema({
            vol.Required("pet_id"): cv.string,
            vol.Optional("name"): cv.string,
            vol.Optional("species"): vol.In(["dog", "cat", "other"]),
            vol.Optional("breed"): cv.string,
            vol.Optional("birth_date"): cv.string,
            vol.Optional("weight_kg"): vol.All(vol.Coerce(float), vol.Range(min=0, max=200)),
            vol.Optional("photo"): cv.string,
        }),
    }
    handlers = {
        "log_weight": log_weight,
        "log_meal": log_meal,
        "log_water": log_water,
        "add_health_event": add_health_event,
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

