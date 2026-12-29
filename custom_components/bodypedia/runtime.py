"""Shared Home Assistant connection and in-memory scale state."""

import asyncio
import logging
from time import monotonic

from bleak import BleakClient, BleakError
from homeassistant.components import bluetooth
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
)
from homeassistant.util import dt as dt_util

from . import DOMAIN
from .discovery import matches_name
from .protocol import NOTIFY, inspect_profile
from .session import Experiment

_LOGGER = logging.getLogger(__name__)


class ScaleRuntime(DataUpdateCoordinator):
    def __init__(self, hass, entry):
        super().__init__(hass, _LOGGER, name=DOMAIN, config_entry=entry)
        self.entry = entry
        self.address = entry.data[CONF_ADDRESS]
        self.device_info = DeviceInfo(
            identifiers={(DOMAIN, self.address)}, name=entry.title
        )
        self.lock = asyncio.Lock()
        self.last_seen = None
        self.automatic = False
        self.sync_clock = False
        self.trace = {}
        self.data = {"status": "idle"}

    @callback
    def update(self, **values):
        self.async_set_updated_data({**self.data, **values})

    @callback
    def advertisement(self, info, change):
        now = monotonic()
        wake = self.last_seen is None or now - self.last_seen > 30
        self.last_seen = now
        if wake and self.automatic and not self.lock.locked():
            self.entry.async_create_background_task(
                self.hass, self.automatic_measure(), "BodyPedia measurement"
            )

    async def automatic_measure(self):
        if not self.automatic:
            return
        try:
            await self.connect(measure=True)
        except HomeAssistantError as exc:
            _LOGGER.debug("Automatic measurement stopped: %s", exc)

    def record(self, event, data=None, **fields):
        if event == "services":
            self.trace["services"] = data
        elif event == "read_response":
            self.scale_name = bytes.fromhex(data).decode("ascii")
        elif event == "command_attempt":
            self.update(status=fields["command"])
        elif event == "ready":
            self.update(status="listening")
        elif event == "experiment_summary":
            self.trace["session"] = {"outcome": data, **fields}
        elif event == "weight":
            values = {"live": data["weight"]}
            if data["stable_weight"] > 0:
                values["stable"] = data["stable_weight"]
            self.update(**values)
        elif event == "impedance" and data["frequency_khz"]:
            self.update(
                **{
                    f"{key}_{data['frequency_khz']}": value
                    for key, value in data["segments"].items()
                }
            )
        elif event == "impedance_error":
            self.update(status="impedance_error")

    async def connect(self, *, measure):
        if self.lock.locked():
            raise HomeAssistantError("Scale is busy")
        async with self.lock:
            self.trace.clear()
            device = bluetooth.async_ble_device_from_address(
                self.hass, self.address, connectable=True
            )
            if device is None:
                self.update(status="unavailable")
                raise HomeAssistantError("Wake the scale and retry")
            self.update(status="connecting")
            session = None

            def disconnected(_):
                if session:
                    session.disconnect()

            try:
                async with (
                    asyncio.timeout(100),
                    BleakClient(
                        device,
                        pair=False,
                        timeout=20,
                        disconnected_callback=disconnected,
                    ) as client,
                ):
                    expected = device.name if matches_name(device.name) else None
                    await inspect_profile(
                        client, record=self.record, expected_name=expected
                    )
                    if measure:
                        session = Experiment(client, self.scale_name, self.record)
                        await client.start_notify(
                            NOTIFY, lambda _, packet: session.receive(bytes(packet))
                        )
                        await session.run(
                            60,
                            sync_clock=self.sync_clock,
                            stop_on_stable=True,
                            local_now=dt_util.now,
                        )
                        if client.is_connected:
                            await client.stop_notify(NOTIFY)
                if session is None:
                    self.update(status="inspected")
                else:
                    self.update(
                        status="stable" if session.stable else "no_stable_reading"
                    )
            except (ValueError, BleakError, OSError) as err:
                phase = session.stage if session else "connection"
                if session and session.stable:
                    self.update(status="stable")
                    self.trace["cleanup_error"] = type(err).__name__
                    return
                self.update(status=f"{phase}_failed")
                raise HomeAssistantError(f"Scale stopped at {phase}") from err
            finally:
                if session:
                    session.disconnect()
                if measure:
                    self.update(live=None)


class ScaleEntity(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, runtime, key, name):
        super().__init__(runtime)
        self._attr_device_info = runtime.device_info
        self._attr_unique_id = f"{runtime.address}_{key}"
        self._attr_name = name
        self.key = key
