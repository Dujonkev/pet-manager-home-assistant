"""Repair issue management for broken linked entities in Pet Manager."""

from __future__ import annotations

from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er, issue_registry as ir

from .const import ALL_LINKED_ENTITY_OPTIONS, DOMAIN
from .models import PetManagerConfigEntry


def _issue_id(entry_id: str, option_key: str) -> str:
    return f"missing_linked_entity_{entry_id}_{option_key}"


@callback
def async_check_linked_entities(hass: HomeAssistant, entry: PetManagerConfigEntry) -> None:
    """Create or clear repair issues for linked entities configured in options."""
    ent_reg = er.async_get(hass)
    pet_name = str(entry.data.get("name") or entry.data.get("pet_id") or entry.title)

    for option_key in ALL_LINKED_ENTITY_OPTIONS:
        issue_id = _issue_id(entry.entry_id, option_key)
        entity_id = entry.options.get(option_key)
        if not entity_id:
            ir.async_delete_issue(hass, DOMAIN, issue_id)
            continue

        exists = hass.states.get(entity_id) is not None or ent_reg.async_get(entity_id) is not None
        if exists:
            ir.async_delete_issue(hass, DOMAIN, issue_id)
        else:
            ir.async_create_issue(
                hass,
                DOMAIN,
                issue_id,
                is_fixable=False,
                is_persistent=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key="missing_linked_entity",
                translation_placeholders={
                    "pet_name": pet_name,
                    "entity_id": str(entity_id),
                },
            )


@callback
def async_schedule_linked_entity_check(hass: HomeAssistant, entry: PetManagerConfigEntry) -> None:
    """Run linked-entity verification immediately if HA is running, else after startup."""
    if hass.is_running:
        async_check_linked_entities(hass, entry)
        return

    @callback
    def _on_started(_event: Event) -> None:
        async_check_linked_entities(hass, entry)

    entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, _on_started))


@callback
def async_clear_linked_entity_issues(hass: HomeAssistant, entry: PetManagerConfigEntry) -> None:
    """Remove all repair issues associated with a config entry."""
    for option_key in ALL_LINKED_ENTITY_OPTIONS:
        ir.async_delete_issue(hass, DOMAIN, _issue_id(entry.entry_id, option_key))
