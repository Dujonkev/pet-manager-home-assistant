"""Link a pet to its Tractive collar, through Tractive Plus and/or the official integration."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE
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

# Collar control -> key of its switch in Tractive Plus and in the official integration.
COLLAR_CONTROLS = {
    "buzzer": ("buzzer_control", "buzzer"),
    "led": ("led_control", "led"),
    "live": ("live_tracking", "live_tracking"),
}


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

    The buzzer, led and live switches exist in both integrations: `<control>_plus` and
    `<control>_official` are returned apart, because each one has its own strength.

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
            elif entity.domain == "switch":
                for control, (_, key) in COLLAR_CONTROLS.items():
                    if entity.unique_id.endswith(f"_{key}"):
                        official[control] = entity.entity_id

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
    for control, (key, _) in COLLAR_CONTROLS.items():
        found[f"{control}_plus"] = plus.get(("switch", f"{tracker_id}_plus_{key}"))
        found[f"{control}_official"] = official.get(control)
    return {key: value for key, value in found.items() if value}


@callback
def async_collar_states(hass: HomeAssistant, device_id: str | None) -> dict[str, bool | None]:
    """Return the controls of the collar: True, False, or None when the state is unknown.

    The official integration is told by the collar when they change (the buzzer stops on its
    own, for example), so its state comes first. A control without any switch is left out.
    """
    found = async_tractive_entities(hass, device_id)
    states: dict[str, bool | None] = {}
    for control in COLLAR_CONTROLS:
        entities = [found.get(f"{control}_official"), found.get(f"{control}_plus")]
        if not any(entities):
            continue
        known = [state.state for e in entities if e and (state := hass.states.get(e))]
        states[control] = next((value == "on" for value in known if value in ("on", "off")), None)
    return states


@callback
def async_collar_switch(hass: HomeAssistant, device_id: str | None, control: str) -> str | None:
    """Return the available switch of a collar control.

    Tractive Plus comes first: it reports a refused command, the official one only logs it.
    """
    found = async_tractive_entities(hass, device_id)
    for source in ("plus", "official"):
        entity_id = found.get(f"{control}_{source}")
        state = hass.states.get(entity_id) if entity_id else None
        if state is not None and state.state != STATE_UNAVAILABLE:
            return entity_id
    return None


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
