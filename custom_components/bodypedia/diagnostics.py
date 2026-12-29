"""Only expose the GATT schema from the last successful inspection."""


async def async_get_config_entry_diagnostics(hass, entry):
    return dict(entry.runtime_data)
