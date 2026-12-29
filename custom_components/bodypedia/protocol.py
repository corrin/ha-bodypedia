"""Bluetooth profile observed on a BodyPedia scale."""

from .discovery import matches_name

DEVICE_NAME = "00002a00-0000-1000-8000-00805f9b34fb"
UART = "6e400001-b5a3-f393-e0a9-e50e24dcca9e"
COMMAND = "6e400002-b5a3-f393-e0a9-e50e24dcca9e"
NOTIFY = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"


async def inspect_profile(client, *, record=None, expected_name=None):
    services = []
    for service in client.services:
        chars = [
            {"uuid": c.uuid, "properties": sorted(c.properties)}
            for c in service.characteristics
        ]
        services.append({"uuid": service.uuid, "characteristics": chars})
    if record:
        record("services", services)
    uart = {
        c["uuid"]: c["properties"]
        for s in services
        if s["uuid"] == UART
        for c in s["characteristics"]
    }
    if "write" not in uart.get(COMMAND, ()) or "notify" not in uart.get(NOTIFY, ()):
        raise ValueError("Unrecognised service layout")
    if record:
        record("read_attempt", DEVICE_NAME)
    raw = bytes(await client.read_gatt_char(DEVICE_NAME))
    if record:
        record("read_response", raw.hex(), characteristic=DEVICE_NAME)
    name = raw.decode("ascii")
    if not matches_name(name):
        raise ValueError("Unrecognised device name")
    if expected_name is not None and name != expected_name:
        raise ValueError("Scan response and GATT names differ")
    return services
