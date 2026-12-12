from __future__ import annotations

import re
import unicodedata

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers import selector

from .const import (
    DOMAIN, CONF_NAME, CONF_SPECIES, CONF_BREED, CONF_BIRTH_DATE,
    CONF_WEIGHT, CONF_PHOTO, CONF_TRACKER, CONF_WALK_LOCATION,
    CONF_TRACKER_BATTERY, CONF_TRACKER_ACTIVITY,
)


def _slug(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_") or "animal"


class PetManagerConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if user_input is not None:
            pet_id = _slug(user_input[CONF_NAME])
            await self.async_set_unique_id(pet_id)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=user_input[CONF_NAME],
                data={**user_input, "pet_id": pet_id, "kind": "pet"},
            )

        schema = vol.Schema({
            vol.Required(CONF_NAME): str,
            vol.Required(CONF_SPECIES, default="dog"): selector.SelectSelector(
                selector.SelectSelectorConfig(options=[
                    {"value": "dog", "label": "Chien"},
                    {"value": "cat", "label": "Chat"},
                    {"value": "other", "label": "Autre"},
                ], mode=selector.SelectSelectorMode.DROPDOWN)
            ),
            vol.Optional(CONF_BREED): str,
            vol.Optional(CONF_BIRTH_DATE): selector.DateSelector(),
            vol.Optional(CONF_WEIGHT): vol.Coerce(float),
            vol.Optional(CONF_PHOTO): str,
        })
        return self.async_show_form(step_id="user", data_schema=schema)

    @staticmethod
    def async_get_options_flow(config_entry):
        return PetManagerOptionsFlow(config_entry)


class PetManagerOptionsFlow(config_entries.OptionsFlow):
    def __init__(self, config_entry):
        self.config_entry = config_entry

    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        current = self.config_entry.options
        entity = selector.EntitySelector(
            selector.EntitySelectorConfig(domain=["device_tracker"])
        )
        sensors = selector.EntitySelector(
            selector.EntitySelectorConfig(domain=["sensor"])
        )
        schema = vol.Schema({
            vol.Optional(CONF_TRACKER, default=current.get(CONF_TRACKER)): entity,
            vol.Optional(CONF_WALK_LOCATION, default=current.get(CONF_WALK_LOCATION)): entity,
            vol.Optional(CONF_TRACKER_BATTERY, default=current.get(CONF_TRACKER_BATTERY)): sensors,
            vol.Optional(CONF_TRACKER_ACTIVITY, default=current.get(CONF_TRACKER_ACTIVITY)): sensors,
        })
        return self.async_show_form(step_id="init", data_schema=schema)
