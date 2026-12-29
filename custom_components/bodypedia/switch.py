"""Opt-in clock synchronization and automatic measurement controls."""

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory

from .runtime import ScaleEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(
        [
            Automatic(entry.runtime_data, "automatic", "Measure on wake"),
            ClockSync(
                entry.runtime_data, "sync_clock", "Set scale clock before measuring"
            ),
        ]
    )


class ClockSync(ScaleEntity, SwitchEntity):
    _attr_entity_category = EntityCategory.CONFIG

    @property
    def is_on(self):
        return self.coordinator.sync_clock

    async def async_turn_on(self, **kwargs):
        self.coordinator.sync_clock = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs):
        self.coordinator.sync_clock = False
        self.async_write_ha_state()


class Automatic(ScaleEntity, SwitchEntity):
    _attr_entity_category = EntityCategory.CONFIG

    @property
    def is_on(self):
        return self.coordinator.automatic

    async def async_turn_on(self, **kwargs):
        self.coordinator.automatic = True
        self.coordinator.last_seen = None
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs):
        self.coordinator.automatic = False
        self.async_write_ha_state()
