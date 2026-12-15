from __future__ import annotations

DOMAIN = "pet_manager"
PLATFORMS = ["sensor", "device_tracker"]
CONF_NAME = "name"
CONF_SPECIES = "species"
CONF_BREED = "breed"
CONF_BIRTH_DATE = "birth_date"
CONF_WEIGHT = "weight_kg"
CONF_PHOTO = "photo"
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


SPECIES_LABELS = {"dog": "Chien", "cat": "Chat", "other": "Animal"}


def pet_device_info(entry_data: dict):
    """Regroupe toutes les entités d'un animal sous un même appareil."""
    from homeassistant.helpers.device_registry import DeviceInfo

    return DeviceInfo(
        identifiers={(DOMAIN, entry_data["pet_id"])},
        name=entry_data.get("name") or entry_data["pet_id"],
        manufacturer="Pet Manager",
        model=SPECIES_LABELS.get(entry_data.get("species"), "Animal"),
        model_id=entry_data.get("breed") or None,
    )
