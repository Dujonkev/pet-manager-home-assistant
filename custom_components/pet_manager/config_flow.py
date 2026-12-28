"""Config flow and options flow for Pet Manager."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_BIRTH_DATE,
    CONF_BREED,
    CONF_CARE_NOTIFY_SERVICE,
    CONF_NAME,
    CONF_PHOTO,
    CONF_SHARED_FEEDER_BATTERY,
    CONF_SHARED_FEEDER_BOWL_1,
    CONF_SHARED_FEEDER_BOWL_2,
    CONF_SHARED_FEEDER_PORTIONS,
    CONF_SHARED_FEEDER_REMAINING,
    CONF_SHARED_FOUNTAIN_LEAK,
    CONF_SHARED_FOUNTAIN_LEVEL,
    CONF_SPECIES,
    CONF_TRACKER,
    CONF_TRACKER_ACTIVITY,
    CONF_TRACKER_BATTERY,
    CONF_TRACTIVE_DEVICE,
    CONF_TRACTIVE_LIGHT,
    CONF_TRACTIVE_LIVE,
    CONF_WALK_LOCATION,
    CONF_WEIGHT,
    DOMAIN,
)
from .helpers import PhotoValidationError, slugify_pet_id, validate_photo_input
from .tractive import TRACTIVE_PLUS, async_tractive_entities


def _species_selector() -> selector.SelectSelector:
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=["dog", "cat", "other"],
            mode=selector.SelectSelectorMode.DROPDOWN,
            translation_key="species",
        )
    )


class PetManagerConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Pet Manager."""

    VERSION = 1

    @callback
    def _async_save_and_abort(
        self,
        entry: config_entries.ConfigEntry,
        reason: str = "reconfigure_successful",
        *,
        data_updates: Mapping[str, Any] | None = None,
        **changes: Any,
    ) -> config_entries.ConfigFlowResult:
        """Enregistre les réglages, recharge une seule fois et termine.

        L'écouteur de mise à jour recharge déjà l'intégration : on ne le fait nous-mêmes
        que s'il n'est pas là (entrée en erreur) ou si rien n'a changé.
        """
        if data_updates is not None:
            changes["data"] = {**entry.data, **data_updates}
        listening = bool(entry.update_listeners)
        changed = self.hass.config_entries.async_update_entry(entry, **changes)
        if not (changed and listening):
            self.hass.config_entries.async_schedule_reload(entry.entry_id)
        return self.async_abort(reason=reason)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            pet_id = slugify_pet_id(user_input[CONF_NAME])
            photo = user_input.get(CONF_PHOTO)
            if photo:
                try:
                    stored_photo, image_bytes = validate_photo_input(photo, pet_id)
                except PhotoValidationError as err:
                    errors[CONF_PHOTO] = err.translation_key
                else:
                    if image_bytes is not None:
                        errors[CONF_PHOTO] = "invalid_photo_url"
                    else:
                        user_input = {**user_input, CONF_PHOTO: stored_photo}

            if not errors:
                await self.async_set_unique_id(pet_id)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=user_input[CONF_NAME],
                    data={**user_input, "pet_id": pet_id, "kind": "pet"},
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_NAME): str,
                vol.Required(CONF_SPECIES, default="dog"): _species_selector(),
                vol.Optional(CONF_BREED): str,
                vol.Optional(CONF_BIRTH_DATE): selector.DateSelector(),
                vol.Optional(CONF_WEIGHT): vol.All(vol.Coerce(float), vol.Range(min=0, max=200)),
                vol.Optional(CONF_PHOTO): str,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Allow updating pet profile fields from the integrations UI."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            pet_id = entry.data["pet_id"]
            updated = dict(entry.data)
            updated[CONF_NAME] = user_input[CONF_NAME]
            updated[CONF_SPECIES] = user_input[CONF_SPECIES]
            for opt_key in (CONF_BREED, CONF_BIRTH_DATE, CONF_WEIGHT):
                if opt_key in user_input and user_input[opt_key] not in (None, ""):
                    updated[opt_key] = user_input[opt_key]
                else:
                    updated.pop(opt_key, None)

            photo = user_input.get(CONF_PHOTO, "")
            if photo:
                try:
                    stored_photo, image_bytes = validate_photo_input(photo, pet_id)
                except PhotoValidationError as err:
                    errors[CONF_PHOTO] = err.translation_key
                else:
                    if image_bytes is not None:
                        errors[CONF_PHOTO] = "invalid_photo_url"
                    else:
                        updated[CONF_PHOTO] = stored_photo
            else:
                updated.pop(CONF_PHOTO, None)

            if not errors:
                return self._async_save_and_abort(
                    entry,
                    data=updated,
                    title=updated.get(CONF_NAME, entry.title),
                )

        current = entry.data

        def _opt(key: str) -> vol.Optional:
            val = current.get(key)
            if val not in (None, ""):
                return vol.Optional(key, description={"suggested_value": val})
            return vol.Optional(key)

        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default=current.get(CONF_NAME, entry.title)): str,
                vol.Required(
                    CONF_SPECIES, default=current.get(CONF_SPECIES, "dog")
                ): _species_selector(),
                _opt(CONF_BREED): str,
                _opt(CONF_BIRTH_DATE): selector.DateSelector(),
                _opt(CONF_WEIGHT): vol.All(vol.Coerce(float), vol.Range(min=0, max=200)),
                _opt(CONF_PHOTO): str,
            }
        )
        return self.async_show_form(step_id="reconfigure", data_schema=schema, errors=errors)

    @staticmethod
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> PetManagerOptionsFlow:
        return PetManagerOptionsFlow()


class PetManagerOptionsFlow(config_entries.OptionsFlow):
    """Handle Pet Manager options (GPS, shared devices, care reminder service)."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        errors: dict[str, str] = {}
        current: Mapping[str, Any] = self.config_entry.options
        if user_input is not None:
            cleaned = {key: value for key, value in user_input.items() if value not in (None, "")}
            collar = cleaned.get(CONF_TRACTIVE_DEVICE)
            if not collar:
                cleaned.pop(CONF_TRACTIVE_LIVE, None)
                cleaned.pop(CONF_TRACTIVE_LIGHT, None)
            if (
                collar
                and not cleaned.get(CONF_TRACKER)
                and "position" not in async_tractive_entities(self.hass, collar)
            ):
                errors[CONF_TRACTIVE_DEVICE] = "tractive_no_position"
                current = cleaned
            else:
                return self.async_create_entry(title="", data=cleaned)

        entity = selector.EntitySelector(selector.EntitySelectorConfig(domain=["device_tracker"]))
        sensors = selector.EntitySelector(selector.EntitySelectorConfig(domain=["sensor"]))
        binary_sensors = selector.EntitySelector(
            selector.EntitySelectorConfig(domain=["binary_sensor"])
        )
        numbers = selector.EntitySelector(selector.EntitySelectorConfig(domain=["number"]))
        notify_services = [
            f"notify.{service}"
            for service in sorted(self.hass.services.async_services().get("notify", {}))
        ]
        notify_selector: selector.Selector = (
            selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=notify_services,
                    mode=selector.SelectSelectorMode.DROPDOWN,
                    custom_value=True,
                )
            )
            if notify_services
            else selector.TextSelector()
        )

        def option_key(key: str) -> vol.Optional:
            value = current.get(key)
            if value not in (None, ""):
                return vol.Optional(key, description={"suggested_value": value})
            return vol.Optional(key)

        schema_fields = {
            option_key(CONF_CARE_NOTIFY_SERVICE): notify_selector,
            option_key(CONF_TRACTIVE_DEVICE): selector.DeviceSelector(
                selector.DeviceSelectorConfig(integration=TRACTIVE_PLUS)
            ),
            vol.Optional(
                CONF_TRACTIVE_LIVE, default=current.get(CONF_TRACTIVE_LIVE, True)
            ): selector.BooleanSelector(),
            vol.Optional(
                CONF_TRACTIVE_LIGHT, default=current.get(CONF_TRACTIVE_LIGHT, True)
            ): selector.BooleanSelector(),
            option_key(CONF_TRACKER): entity,
            option_key(CONF_WALK_LOCATION): entity,
            option_key(CONF_TRACKER_BATTERY): sensors,
            option_key(CONF_TRACKER_ACTIVITY): sensors,
            option_key(CONF_SHARED_FEEDER_REMAINING): sensors,
            option_key(CONF_SHARED_FEEDER_BATTERY): sensors,
            option_key(CONF_SHARED_FEEDER_PORTIONS): numbers,
            option_key(CONF_SHARED_FOUNTAIN_LEVEL): sensors,
            option_key(CONF_SHARED_FOUNTAIN_LEAK): binary_sensors,
            option_key(CONF_SHARED_FEEDER_BOWL_1): sensors,
            option_key(CONF_SHARED_FEEDER_BOWL_2): sensors,
        }
        return self.async_show_form(
            step_id="init", data_schema=vol.Schema(schema_fields), errors=errors
        )
