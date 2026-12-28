"""Constants for the Pet Manager integration."""

from __future__ import annotations

from typing import Any

from homeassistant.const import Platform
from homeassistant.helpers.device_registry import DeviceInfo

DOMAIN = "pet_manager"
PHOTOS_DIR = DOMAIN
PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CALENDAR,
    Platform.DEVICE_TRACKER,
    Platform.IMAGE,
]

CONF_NAME = "name"
CONF_SPECIES = "species"
CONF_BREED = "breed"
CONF_BIRTH_DATE = "birth_date"
CONF_WEIGHT = "weight_kg"
CONF_PHOTO = "photo"
CONF_TRACTIVE_DEVICE = "tractive_device"
CONF_TRACTIVE_LIVE = "tractive_live"
CONF_TRACTIVE_LIGHT = "tractive_light"
CONF_TRACKER = "tracker"
CONF_WALK_LOCATION = "walk_location"
CONF_TRACKER_BATTERY = "tracker_battery"
CONF_TRACKER_ACTIVITY = "tracker_activity"
SIGNAL_UPDATE = f"{DOMAIN}_update"
STORAGE_VERSION = 1

CONF_SHARED_FEEDER_REMAINING = "shared_feeder_remaining"
CONF_SHARED_FEEDER_BATTERY = "shared_feeder_battery"
CONF_SHARED_FEEDER_PORTIONS = "shared_feeder_portions"
CONF_SHARED_FOUNTAIN_LEVEL = "shared_fountain_level"
CONF_SHARED_FOUNTAIN_LEAK = "shared_fountain_leak"
CONF_SHARED_FEEDER_BOWL_1 = "shared_feeder_bowl_1"
CONF_SHARED_FEEDER_BOWL_2 = "shared_feeder_bowl_2"
CONF_CARE_NOTIFY_SERVICE = "care_notify_service"

LINKED_SENSOR_OPTIONS: tuple[tuple[str, str, str], ...] = (
    (CONF_TRACKER_BATTERY, "tracker_battery", "mdi:battery"),
    (CONF_TRACKER_ACTIVITY, "tracker_activity", "mdi:run"),
    (CONF_SHARED_FEEDER_REMAINING, "s30d_food_remaining", "mdi:food"),
    (CONF_SHARED_FEEDER_BATTERY, "s30d_battery", "mdi:battery"),
    (CONF_SHARED_FEEDER_PORTIONS, "s30d_manual_portions", "mdi:counter"),
    (CONF_SHARED_FOUNTAIN_LEVEL, "fountain_water_level", "mdi:water"),
    (CONF_SHARED_FOUNTAIN_LEAK, "fountain_leak", "mdi:water-alert"),
    (CONF_SHARED_FEEDER_BOWL_1, "s30d_bowl_1", "mdi:bowl"),
    (CONF_SHARED_FEEDER_BOWL_2, "s30d_bowl_2", "mdi:bowl"),
)

ALL_LINKED_ENTITY_OPTIONS: tuple[str, ...] = (
    CONF_TRACKER,
    CONF_WALK_LOCATION,
    *(opt for opt, _, _ in LINKED_SENSOR_OPTIONS),
)

SPECIES_MODELS = {"dog": "Dog", "cat": "Cat", "other": "Pet"}


def pet_device_info(entry_data: dict[str, Any]) -> DeviceInfo:
    """Group all entities of a pet under one Home Assistant device."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry_data["pet_id"])},
        name=entry_data.get("name") or entry_data["pet_id"],
        manufacturer="Pet Manager",
        model=SPECIES_MODELS.get(entry_data.get("species", ""), "Pet"),
        model_id=entry_data.get("breed") or None,
    )
