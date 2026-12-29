"""Local Bluetooth inspection for BodyPedia scales."""

DOMAIN = "bodypedia"
PLATFORMS = ["button"]


async def async_setup_entry(hass, entry):
    entry.runtime_data = {}
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
