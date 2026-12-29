"""Collect local notifications from one explicitly selected scale."""

import argparse
import asyncio
import json
import tempfile
import time

from bleak import BleakClient, BleakError, BleakScanner

from custom_components.bodypedia.discovery import matches_name
from custom_components.bodypedia.frames import handshake
from custom_components.bodypedia.protocol import COMMAND, NOTIFY, inspect_profile


async def capture(address, duration, start_session):
    device = await BleakScanner.find_device_by_filter(
        lambda device, adv: (
            device.address.upper() == address and matches_name(adv.local_name)
        ),
        timeout=35,
    )
    if device is None:
        raise TimeoutError("No matching active scan response")
    print("Scale found. Connecting and discovering services.", flush=True)
    async with BleakClient(
        device, pair=False, timeout=20, winrt={"use_cached_services": True}
    ) as client:
        print("Connected. Checking the Bluetooth profile.", flush=True)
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

            def receive(_, packet):
                if not stream.closed:
                    record("notification", packet.hex())
                    print(f"Received {len(packet)} bytes", flush=True)

            await client.start_notify(NOTIFY, receive)
            record("subscribed", True)
            if start_session:
                request = handshake()
                record("handshake_attempt", request.hex())
                await client.write_gatt_char(COMMAND, request, response=True)
                record("handshake_write_acknowledged", True)
            print("Subscribed. Waiting for notifications.", flush=True)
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
    parser.add_argument(
        "--handshake",
        action="store_true",
        help="Send the SDK session request after subscribing",
    )
    args = parser.parse_args()
    for attempt in range(3):
        try:
            await capture(args.address, args.seconds, args.handshake)
            return
        except (BleakError, OSError, asyncio.CancelledError) as err:
            # WinRT can cancel a GATT operation independently of the Python task.
            if (
                isinstance(err, asyncio.CancelledError)
                and asyncio.current_task().cancelling()
            ):
                raise
            if attempt == 2:
                raise
            print(f"{type(err).__name__}. Retrying in two seconds.", flush=True)
            await asyncio.sleep(2)


if __name__ == "__main__":
    asyncio.run(main())
