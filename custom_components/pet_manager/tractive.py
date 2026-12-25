"""Link a pet to its Tractive collar, through Tractive Plus and/or the official integration."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .const import (
    CONF_TRACKER,
    CONF_TRACKER_ACTIVITY,
    CONF_TRACKER_BATTERY,
    CONF_TRACTIVE_DEVICE,
)

TRACTIVE_PLUS = "tractive_plus"
TRACTIVE = "tractive"


def _devices_by_identifier(
    dev_reg: dr.DeviceRegistry, identifier: tuple[str, str]
) -> list[dr.DeviceEntry]:
    """Return the devices with this identifier, whichever config entry owns them."""
    if hasattr(dev_reg, "async_get_devices"):
        return dev_reg.async_get_devices(identifiers={identifier})
    # Older Home Assistant versions: an identifier belongs to a single device.
    device = dev_reg.async_get_device(identifiers={identifier})
    return [device] if device else []


@callback
def async_tractive_entities(hass: HomeAssistant, device_id: str | None) -> dict[str, str]:
    """Return the collar entities (position, battery, activity, live) of a Tractive Plus device.

    Both integrations use the same tracker id. The official one pushes positions in real
    time, so its `device_tracker` comes first; Tractive Plus only has one in standalone mode.
    """
    if not device_id:
        return {}
    dev_reg = dr.async_get(hass)
    device = dev_reg.async_get(device_id)
    if device is None:
        return {}
    tracker_ids = [ident[1] for ident in device.identifiers if ident[0] == TRACTIVE_PLUS]
    if not tracker_ids:
        return {}
    tracker_id = tracker_ids[0]

    ent_reg = er.async_get(hass)
    plus: dict[tuple[str, str], str] = {}
    for entity in er.async_entries_for_device(ent_reg, device_id):
        if entity.platform == TRACTIVE_PLUS:
            plus[(entity.domain, entity.unique_id)] = entity.entity_id
    official: dict[str, str] = {}
    for official_device in _devices_by_identifier(dev_reg, (TRACTIVE, tracker_id)):
        for entity in er.async_entries_for_device(ent_reg, official_device.id):
            if entity.platform != TRACTIVE:
                continue
            if entity.domain == "device_tracker":
                official["position"] = entity.entity_id
            elif entity.domain == "sensor" and entity.unique_id.endswith("battery_level"):
                official["battery"] = entity.entity_id
            elif entity.domain == "switch" and entity.unique_id.endswith("live_tracking"):
                official["live"] = entity.entity_id

    activity = next(
        (
            entity_id
            for (domain, unique_id), entity_id in plus.items()
            if domain == "sensor" and unique_id.endswith("activity_active_minutes")
        ),
        None,
    )
    found = {
        "position": official.get("position")
        or plus.get(("device_tracker", f"{tracker_id}_plus_tracker")),
        "battery": official.get("battery")
        or plus.get(("sensor", f"{tracker_id}_plus_battery_level")),
        "activity": activity,
        "live": plus.get(("switch", f"{tracker_id}_plus_live_tracking")) or official.get("live"),
    }
    return {key: value for key, value in found.items() if value}


@callback
def async_linked_options(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    """Return the options, completed by the linked collar. An explicit choice always wins."""
    options = dict(entry.options)
    found = async_tractive_entities(hass, options.get(CONF_TRACTIVE_DEVICE))
    for option, key in (
        (CONF_TRACKER, "position"),
        (CONF_TRACKER_BATTERY, "battery"),
        (CONF_TRACKER_ACTIVITY, "activity"),
    ):
        if not options.get(option) and key in found:
            options[option] = found[key]
    return options
