"""Run from the checkout with python -m tests.ha_smoke in a Core environment."""

import asyncio
import tempfile
from types import MappingProxyType, SimpleNamespace

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import __version__
from homeassistant.core import HomeAssistant

from custom_components.bodypedia import button, diagnostics, sensor, switch
from custom_components.bodypedia.runtime import ScaleRuntime


async def check():
    with tempfile.TemporaryDirectory() as config:
        hass = HomeAssistant(config)
        entry = ConfigEntry(
            version=1,
            minor_version=1,
            domain="bodypedia",
            title="Test",
            data={"address": "test"},
            options={},
            source="user",
            unique_id="test",
            discovery_keys=MappingProxyType({}),
            subentries_data=None,
        )
        runtime = entry.runtime_data = ScaleRuntime(hass, entry)
        entities = []
        for m in (button, sensor, switch):
            await m.async_setup_entry(hass, entry, entities.extend)
        print(__version__, len(entities))
        assert len(entities) == 22 and len({e.unique_id for e in entities}) == 22
        assert not entities[-1].is_on and not entities[-2].is_on
        runtime.record("weight", {"weight": 1, "stable_weight": 2})
        assert entities[3].native_value == 1 and entities[4].native_value == 2
        assert "weight" not in str(
            await diagnostics.async_get_config_entry_diagnostics(hass, entry)
        )
        from unittest.mock import patch

        from custom_components.bodypedia import runtime as module

        from .virtual_scale import VirtualScale

        scale = VirtualScale("00000007")
        device = SimpleNamespace(name=scale.name)
        scale.wake()
        with (
            patch.object(
                module.bluetooth, "async_ble_device_from_address", return_value=device
            ),
            patch.object(module, "BleakClient", return_value=scale),
        ):
            await entities[0].async_press()
            assert runtime.data["status"] == "inspected"
            from homeassistant.exceptions import HomeAssistantError

            device.name = "B_P_00000009"
            with patch.object(scale, "write_gatt_char") as write:
                try:
                    await entities[1].async_press()
                except HomeAssistantError:
                    pass
                assert runtime.data["status"] == "connection_failed"
                write.assert_not_called()
            device.name = None
            print("name mismatch rejected before writes")

            try:
                await entities[1].async_press()
            except HomeAssistantError:
                pass
            assert runtime.data["status"] == "live_failed", runtime.data
            print("inspection and timeout OK")
            scale.set_load(123)
            with patch.object(entities[-1], "async_write_ha_state"):
                await entities[-1].async_turn_on()
            await entities[1].async_press()
            assert runtime.data["status"] == "stable"
            assert entities[4].native_value == 12.3 and entities[3].native_value is None
            assert runtime.trace["session"]["outcome"] == "stable"
            print("clock sync and stable weight OK")
            print(
                list(
                    (
                        await diagnostics.async_get_config_entry_diagnostics(
                            hass, entry
                        )
                    ).keys()
                )
            )
        await runtime.async_shutdown()


if __name__ == "__main__":
    asyncio.run(check())
