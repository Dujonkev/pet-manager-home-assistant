from __future__ import annotations

import logging
from datetime import datetime

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers.storage import Store
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util

from .const import DOMAIN, PLATFORMS, SIGNAL_UPDATE, STORAGE_VERSION

_LOGGER = logging.getLogger(__name__)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    hass.data.setdefault(DOMAIN, {"pets": {}, "services_registered": False})
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    data = hass.data.setdefault(DOMAIN, {"pets": {}, "services_registered": False})
    pet_id = entry.data["pet_id"]
    store = Store(hass, STORAGE_VERSION, f"{DOMAIN}_{pet_id}")
    saved = await store.async_load() or {"records": [], "active_walk": None}
    pet = {"entry": entry, "store": store, "records": saved.get("records", []),
           "active_walk": saved.get("active_walk")}
    data["pets"][pet_id] = pet

    if not data["services_registered"]:
        _register_services(hass)
        data["services_registered"] = True

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry):
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data[DOMAIN]["pets"].pop(entry.data["pet_id"], None)
        if not hass.data[DOMAIN]["pets"] and hass.data[DOMAIN]["services_registered"]:
            for name in ("log_weight", "log_meal", "log_water", "add_health_event",
                         "start_walk", "log_potty", "end_walk"):
                hass.services.async_remove(DOMAIN, name)
            hass.data[DOMAIN]["services_registered"] = False
    return unloaded


def _register_services(hass: HomeAssistant):
    def get_pet(call: ServiceCall):
        pet = hass.data[DOMAIN]["pets"].get(call.data["pet_id"])
        if pet is None:
            raise vol.Invalid(f"Animal inconnu : {call.data['pet_id']}")
        return pet

    async def save(pet):
        await pet["store"].async_save({
            "records": pet["records"], "active_walk": pet["active_walk"]
        })
        hass.bus.async_fire(f"{SIGNAL_UPDATE}_{pet['entry'].data['pet_id']}")

    async def add_record(call, kind, value_key=None):
        pet = get_pet(call)
        record = {"type": kind, "created_at": dt_util.now().isoformat(),
                  "note": call.data.get("note", "")}
        if value_key:
            record["value"] = call.data[value_key]
        for key in ("unit", "category", "title", "description", "due_date"):
            if key in call.data:
                record[key] = call.data[key]
        pet["records"].append(record)
        await save(pet)

    async def start_walk(call):
        pet = get_pet(call)
        if pet["active_walk"]:
            raise vol.Invalid("Une promenade est déjà en cours.")
        pet["active_walk"] = {"started_at": dt_util.now().isoformat(), "events": []}
        await save(pet)

    async def log_potty(call):
        pet = get_pet(call)
        if not pet["active_walk"]:
            raise vol.Invalid("Démarre une promenade avant d'enregistrer un besoin.")
        options = pet["entry"].options
        entity_id = options.get("walk_location") or options.get("tracker")
        state = hass.states.get(entity_id) if entity_id else None
        location = {}
        if state:
            lat = state.attributes.get("latitude")
            lon = state.attributes.get("longitude")
            if lat is not None and lon is not None:
                location = {"latitude": float(lat), "longitude": float(lon),
                            "location_entity": entity_id}
        event = {"type": call.data["potty_type"], "created_at": dt_util.now().isoformat(),
                 "note": call.data.get("note", ""), **location}
        pet["active_walk"]["events"].append(event)
        await save(pet)

    async def end_walk(call):
        pet = get_pet(call)
        walk = pet["active_walk"]
        if not walk:
            raise vol.Invalid("Aucune promenade active à terminer.")
        ended = dt_util.now()
        started = dt_util.parse_datetime(walk["started_at"])
        duration = max(0, int((ended - started).total_seconds())) if started else 0
        events = walk["events"]
        pet["records"].append({
            "type": "walk", "created_at": ended.isoformat(),
            "started_at": walk["started_at"], "duration_seconds": duration,
            "pee_count": sum(e["type"] == "pee" for e in events),
            "poop_count": sum(e["type"] == "poop" for e in events),
            "events": events, "note": call.data.get("note", "")
        })
        pet["active_walk"] = None
        await save(pet)

    schemas = {
        "log_weight": (lambda c: add_record(c, "weight", "weight_kg"),
                       vol.Schema({vol.Required("pet_id"): cv.string,
                                   vol.Required("weight_kg"): vol.All(vol.Coerce(float), vol.Range(min=0, max=200)),
                                   vol.Optional("note", default=""): cv.string})),
        "log_meal": (lambda c: add_record(c, "meal", "amount_g"),
                     vol.Schema({vol.Required("pet_id"): cv.string, vol.Required("amount_g"): vol.Coerce(float),
                                 vol.Optional("note", default=""): cv.string})),
        "log_water": (lambda c: add_record(c, "water", "amount_ml"),
                      vol.Schema({vol.Required("pet_id"): cv.string, vol.Required("amount_ml"): vol.Coerce(float),
                                  vol.Optional("note", default=""): cv.string})),
        "add_health_event": (lambda c: add_record(c, "health_event"),
                             vol.Schema({vol.Required("pet_id"): cv.string, vol.Required("category"): cv.string,
                                         vol.Required("title"): cv.string, vol.Optional("description", default=""): cv.string,
                                         vol.Optional("due_date"): cv.string, vol.Optional("note", default=""): cv.string})),
        "start_walk": (start_walk, vol.Schema({vol.Required("pet_id"): cv.string})),
        "log_potty": (log_potty, vol.Schema({vol.Required("pet_id"): cv.string,
                                             vol.Required("potty_type"): vol.In(["pee", "poop"]),
                                             vol.Optional("note", default=""): cv.string})),
        "end_walk": (end_walk, vol.Schema({vol.Required("pet_id"): cv.string,
                                           vol.Optional("note", default=""): cv.string})),
    }
    for name, (handler, schema) in schemas.items():
        hass.services.async_register(DOMAIN, name, handler, schema=schema)
