"""Compare nearby advertisements before and after waking a scale."""

import asyncio
from time import monotonic

from bleak import BleakScanner


async def main():
    last_seen = {}
    started = monotonic()

    def observe(device, advertisement):
        elapsed = monotonic() - started
        previous = last_seen.get(device.address)
        last_seen[device.address] = elapsed
        if elapsed < 15 or (previous is not None and elapsed - previous < 10):
            return
        print(
            f"{elapsed:5.1f}s",
            device.address,
            repr(advertisement.local_name),
            advertisement.rssi,
            "dBm",
            "services",
            advertisement.service_uuids,
            "manufacturer IDs",
            sorted(advertisement.manufacturer_data),
            flush=True,
        )

    print("Leave the scale asleep for 15 seconds.", flush=True)
    async with BleakScanner(observe, scanning_mode="active"):
        await asyncio.sleep(15)
        print(
            "Wake the scale. Repeat after the display goes dark. Watching for 90 seconds.",
            flush=True,
        )
        await asyncio.sleep(90)


if __name__ == "__main__":
    asyncio.run(main())
