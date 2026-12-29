"""Explicit inspection and weight collection."""

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory

from .runtime import ScaleEntity


async def async_setup_entry(hass, entry, async_add_entities):
    runtime = entry.runtime_data
    async_add_entities(
        [
            InspectButton(runtime, "inspect", "Inspect Bluetooth services"),
            MeasureButton(runtime, "measure", "Measure weight"),
        ]
    )


class InspectButton(ScaleEntity, ButtonEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    async def async_press(self):
        await self.coordinator.connect(measure=False)


class MeasureButton(ScaleEntity, ButtonEntity):
    async def async_press(self):
        await self.coordinator.connect(measure=True)
