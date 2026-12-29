"""Local Bluetooth inspection for BodyPedia scales."""

DOMAIN = "bodypedia"
PLATFORMS = ["button", "sensor", "switch"]


async def async_setup_entry(hass, entry):
    from homeassistant.components import bluetooth

    from .runtime import ScaleRuntime

    runtime = entry.runtime_data = ScaleRuntime(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(
        bluetooth.async_register_callback(
            hass,
            runtime.advertisement,
            {"address": runtime.address, "connectable": True},
            bluetooth.BluetoothScanningMode.PASSIVE,
            replay=bluetooth.BluetoothCallbackReplay.DISABLED,
        )
    )
    return True


async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
