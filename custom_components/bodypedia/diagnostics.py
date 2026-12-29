"""Expose session progress without identifiers or measurements."""


async def async_get_config_entry_diagnostics(hass, entry):
    return dict(entry.runtime_data.trace)
