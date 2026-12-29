"""User-initiated GATT inspection."""

import asyncio

from bleak import BleakClient, BleakError
from homeassistant.components import bluetooth
from homeassistant.components.button import ButtonEntity
from homeassistant.const import CONF_ADDRESS, EntityCategory
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo

from . import DOMAIN
from .protocol import inspect_profile


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([InspectButton(entry)])


class InspectButton(ButtonEntity):
    _attr_has_entity_name = True
    _attr_name = "Inspect Bluetooth services"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, entry):
        self.entry = entry
        self.address = entry.data[CONF_ADDRESS]
        self._attr_unique_id = f"{self.address}_inspect"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self.address)}, name=entry.title
        )
        self.lock = asyncio.Lock()

    async def async_press(self):
        if self.lock.locked():
            raise HomeAssistantError("Inspection already in progress")
        async with self.lock:
            device = bluetooth.async_ble_device_from_address(
                self.hass, self.address, connectable=True
            )
            if device is None:
                raise HomeAssistantError("Wake the scale and retry")
            try:
                async with (
                    asyncio.timeout(25),
                    BleakClient(device, pair=False) as client,
                ):
                    services = await inspect_profile(client)
            except ValueError as err:
                raise HomeAssistantError(
                    "Unexpected scale name or Bluetooth profile"
                ) from err
            except (BleakError, OSError, TimeoutError) as err:
                raise HomeAssistantError(
                    "Could not inspect the scale. Wake it and retry."
                ) from err
            self.entry.runtime_data["services"] = services
