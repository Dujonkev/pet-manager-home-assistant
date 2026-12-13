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
    CONF_SHARED_FEEDER_REMAINING, CONF_SHARED_FEEDER_BATTERY,
    CONF_SHARED_FEEDER_PORTIONS, CONF_SHARED_FOUNTAIN_LEVEL,
    CONF_SHARED_FOUNTAIN_LEAK, CONF_SHARED_FEEDER_BOWL_1,
    CONF_SHARED_FEEDER_BOWL_2, CONF_CARE_NOTIFY_SERVICE,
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
        return PetManagerOptionsFlow()


class PetManagerOptionsFlow(config_entries.OptionsFlow):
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
        binary_sensors = selector.EntitySelector(
            selector.EntitySelectorConfig(domain=["binary_sensor"])
        )
        numbers = selector.EntitySelector(
            selector.EntitySelectorConfig(domain=["number"])
        )
        notify_services = [
            {"value": f"notify.{service}", "label": f"notify.{service}"}
            for service in self.hass.services.async_services().get("notify", {})
        ]
        notify_selector = (
            selector.SelectSelector(selector.SelectSelectorConfig(
                options=notify_services, mode=selector.SelectSelectorMode.DROPDOWN
            )) if notify_services else selector.TextSelector()
        )
        schema_fields = {
            vol.Optional(CONF_CARE_NOTIFY_SERVICE, default=current.get(CONF_CARE_NOTIFY_SERVICE)): notify_selector,
            vol.Optional(CONF_TRACKER, default=current.get(CONF_TRACKER)): entity,
            vol.Optional(CONF_WALK_LOCATION, default=current.get(CONF_WALK_LOCATION)): entity,
            vol.Optional(CONF_TRACKER_BATTERY, default=current.get(CONF_TRACKER_BATTERY)): sensors,
            vol.Optional(CONF_TRACKER_ACTIVITY, default=current.get(CONF_TRACKER_ACTIVITY)): sensors,
        }
        if self.config_entry.data.get("pet_id") == "django":
            schema_fields.update({
                vol.Optional(CONF_SHARED_FEEDER_REMAINING, default=current.get(CONF_SHARED_FEEDER_REMAINING, "sensor.s30d_food_remaining")): sensors,
                vol.Optional(CONF_SHARED_FEEDER_BATTERY, default=current.get(CONF_SHARED_FEEDER_BATTERY, "sensor.s30d_battery")): sensors,
                vol.Optional(CONF_SHARED_FEEDER_PORTIONS, default=current.get(CONF_SHARED_FEEDER_PORTIONS, "number.s30d_manual_feed_portions")): numbers,
                vol.Optional(CONF_SHARED_FOUNTAIN_LEVEL, default=current.get(CONF_SHARED_FOUNTAIN_LEVEL, "sensor.fontaine_a_eaux_niveau_d_eau")): sensors,
                vol.Optional(CONF_SHARED_FOUNTAIN_LEAK, default=current.get(CONF_SHARED_FOUNTAIN_LEAK, "binary_sensor.fuite_gamelle_water_leak")): binary_sensors,
                vol.Optional(CONF_SHARED_FEEDER_BOWL_1, default=current.get(CONF_SHARED_FEEDER_BOWL_1)): sensors,
                vol.Optional(CONF_SHARED_FEEDER_BOWL_2, default=current.get(CONF_SHARED_FEEDER_BOWL_2)): sensors,
            })
        return self.async_show_form(step_id="init", data_schema=vol.Schema(schema_fields))
