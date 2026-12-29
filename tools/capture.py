"""Collect local notifications from one explicitly selected scale."""

import argparse
import asyncio
import json
import tempfile
import time

from bleak import BleakClient, BleakError, BleakScanner

from custom_components.bodypedia.discovery import matches_name
from custom_components.bodypedia.protocol import NOTIFY, inspect_profile


async def capture(address, duration):
    device = await BleakScanner.find_device_by_filter(
        lambda device, adv: (
            device.address.upper() == address and matches_name(adv.local_name)
        ),
        timeout=35,
    )
    if device is None:
        raise TimeoutError("No matching active scan response")
    async with BleakClient(device, pair=False, timeout=20) as client:
        services = await inspect_profile(client)
        with tempfile.NamedTemporaryFile(
            mode="w", prefix="scale-", suffix=".jsonl", delete=False
        ) as stream:
            print(stream.name, flush=True)

            def record(event, data):
                print(
                    json.dumps({"time": time.time(), "event": event, "data": data}),
                    file=stream,
                    flush=True,
                )

            record("services", services)
            await client.start_notify(
                NOTIFY, lambda _, packet: record("notification", packet.hex())
            )
            record("subscribed", True)
            for _ in range(duration):
                if not client.is_connected:
                    break
                await asyncio.sleep(1)
            if client.is_connected:
                await client.stop_notify(NOTIFY)
            record("finished", client.is_connected)


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("address", type=str.upper)
    parser.add_argument("--seconds", type=int, default=60)
    args = parser.parse_args()
    for attempt in range(3):
        try:
            await capture(args.address, args.seconds)
            return
        except (BleakError, OSError) as err:
            if attempt == 2:
                raise
            print(f"{type(err).__name__}. Wake the scale to retry.", flush=True)
            await asyncio.sleep(2)


if __name__ == "__main__":
    asyncio.run(main())
