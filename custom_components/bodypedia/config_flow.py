"""Manual selection prevents connections based on ambiguous advertisements."""

import re

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.components import bluetooth
from homeassistant.const import CONF_ADDRESS

from . import DOMAIN
from .discovery import matches_name


class BodyPediaFlow(config_entries.ConfigFlow, domain=DOMAIN):
    async def async_step_bluetooth(self, discovery_info):
        if not matches_name(discovery_info.name):
            return self.async_abort(reason="unsupported")
        self.address = discovery_info.address.upper()
        await self.async_set_unique_id(self.address)
        self._abort_if_unique_id_configured()
        self.context["title_placeholders"] = {"name": discovery_info.name}
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input=None):
        if user_input is not None:
            return await self.async_step_user({CONF_ADDRESS: self.address})
        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema({}),
            description_placeholders={"address": self.address},
        )

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            address = user_input[CONF_ADDRESS].strip().upper()
            if not re.fullmatch(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}", address):
                errors["base"] = "invalid_address"
            else:
                await self.async_set_unique_id(address)
                self._abort_if_unique_id_configured()
                if (
                    bluetooth.async_ble_device_from_address(
                        self.hass, address, connectable=True
                    )
                    is not None
                ):
                    return self.async_create_entry(
                        title=f"BodyPedia {address[-5:]}", data={CONF_ADDRESS: address}
                    )
                errors["base"] = "not_seen"
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_ADDRESS): str}),
            errors=errors,
        )
