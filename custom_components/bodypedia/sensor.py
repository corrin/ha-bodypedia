"""Scale readings in display units and raw SDK segment values."""

from homeassistant.components.sensor import SensorEntity
from homeassistant.const import EntityCategory

from .measurements import SEGMENTS
from .runtime import ScaleEntity


async def async_setup_entry(hass, entry, async_add_entities):
    runtime = entry.runtime_data
    sensors = [
        Status(runtime, "status", "Session"),
        Reading(runtime, "live", "Live weight"),
        Reading(runtime, "stable", "Last stable weight"),
    ]
    sensors.extend(
        Segment(
            runtime,
            f"{part}_{frequency}",
            f"{part.replace('_', ' ').capitalize()} {frequency} kHz",
        )
        for frequency in (5, 50, 250)
        for part in SEGMENTS
    )
    async_add_entities(sensors)


class Reading(ScaleEntity, SensorEntity):
    @property
    def native_value(self):
        return self.coordinator.data.get(self.key)


class Status(Reading):
    _attr_entity_category = EntityCategory.DIAGNOSTIC


class Segment(Reading):
    _attr_entity_registry_enabled_default = False
    _attr_entity_category = EntityCategory.DIAGNOSTIC
