"""Record one scale's Bluetooth activity, including unsuccessful attempts."""

import argparse
import asyncio
import json
import platform
import time
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from uuid import uuid4

from bleak import BleakClient, BleakError, BleakScanner

from custom_components.bodypedia.discovery import matches_name
from custom_components.bodypedia.frames import handshake
from custom_components.bodypedia.protocol import COMMAND, NOTIFY, inspect_profile
from custom_components.bodypedia.session import Experiment

ARCHIVE = Path(__file__).resolve().parents[1] / "captures"


class Recorder:
    def __init__(self, stream):
        self.stream = stream
        self.start = time.monotonic_ns()
        self.seq = 0

    def __call__(self, event, data=None, *, attempt=0, **fields):
        if self.stream.closed:
            return
        self.seq += 1
        row = dict(
            time=time.time(),
            elapsed_ns=time.monotonic_ns() - self.start,
            seq=self.seq,
            attempt=attempt,
            event=event,
            data=data,
            **fields,
        )
        print(json.dumps(row), file=self.stream, flush=True)


async def capture(args, record):
    detected_name = None

    def match(device, adv):
        nonlocal detected_name
        if device.address.upper() != args.address:
            return False
        record(
            "advertisement",
            {
                "name": adv.local_name,
                "rssi": adv.rssi,
                "tx_power": adv.tx_power,
                "services": adv.service_uuids,
                "manufacturer": {k: v.hex() for k, v in adv.manufacturer_data.items()},
                "service_data": {k: v.hex() for k, v in adv.service_data.items()},
            },
        )
        if matches_name(adv.local_name):
            detected_name = adv.local_name
            return True
        return False

    record("scan_start")
    device = await BleakScanner.find_device_by_filter(match, timeout=args.scan_timeout)
    if device is None:
        raise TimeoutError("No matching active scan response")
    record("connect_attempt")
    disconnected = asyncio.Event()
    experiment = None

    def on_disconnect(_):
        record("disconnected")
        disconnected.set()
        if experiment:
            experiment.disconnect()

    async with BleakClient(
        device,
        pair=False,
        timeout=20,
        winrt={"use_cached_services": True},
        disconnected_callback=on_disconnect,
    ) as client:
        record("connected")
        await inspect_profile(client, record=record, expected_name=detected_name)
        if args.experiment:
            experiment = Experiment(client, detected_name, record)

        def receive(characteristic, packet):
            record(
                "notification",
                packet.hex(),
                characteristic=characteristic.uuid,
                handle=characteristic.handle,
            )
            if experiment:
                experiment.receive(bytes(packet))
            else:
                print(f"Received {len(packet)} bytes", flush=True)

        record("subscribe_attempt", NOTIFY)
        await client.start_notify(NOTIFY, receive)
        record("subscribed", True, characteristic=NOTIFY)
        if experiment:
            await experiment.run(
                args.seconds,
                settle_ms=args.settle_ms,
                **{
                    key: getattr(args, key)
                    for key in (
                        "sync_clock",
                        "setup",
                        "history_count",
                        "unit",
                        "body",
                        "body_feedback",
                        "flutter_timing",
                    )
                    if getattr(args, key, None)
                },
            )
            if client.is_connected:
                record("unsubscribe_attempt", NOTIFY)
                await client.stop_notify(NOTIFY)
                record("unsubscribed", NOTIFY)
            record("finished", client.is_connected)
            return
        if args.handshake:
            request = handshake()
            record("handshake_attempt", request.hex(), characteristic=COMMAND)
            await client.write_gatt_char(COMMAND, request, response=True)
            record("handshake_write_acknowledged", True, characteristic=COMMAND)
        print("Subscribed. Waiting for notifications.", flush=True)
        try:
            await asyncio.wait_for(disconnected.wait(), args.seconds)
        except TimeoutError:
            if client.is_connected:
                record("unsubscribe_attempt", NOTIFY)
                await client.stop_notify(NOTIFY)
                record("unsubscribed", NOTIFY)
        record("finished", client.is_connected)


async def run(args, log):
    log(
        "start",
        vars(args),
        bleak=version("bleak"),
        platform=platform.system(),
        python=platform.python_version(),
    )
    for attempt in range(1, args.attempts + 1):
        wrote_command = False

        def record(event, data=None, *, attempt=attempt, **fields):
            nonlocal wrote_command
            if event in {"command_attempt", "handshake_attempt"}:
                wrote_command = True
            log(event, data, attempt=attempt, **fields)

        try:
            await capture(args, record)
        except (Exception, asyncio.CancelledError) as err:
            record("error", str(err), error_type=type(err).__name__)
            # WinRT can cancel a GATT operation independently of the Python task.
            if (
                isinstance(err, asyncio.CancelledError)
                and asyncio.current_task().cancelling()
            ):
                raise
            if (
                wrote_command
                or attempt == args.attempts
                or not isinstance(err, (BleakError, OSError, asyncio.CancelledError))
            ):
                raise
            record("retry", 2)
            print(f"{type(err).__name__}. Retrying in two seconds.", flush=True)
            await asyncio.sleep(2)
        else:
            return


def positive(value):
    if int(value) < 1:
        raise argparse.ArgumentTypeError("Expected a positive integer")
    return int(value)


async def main(argv=None, *, on_open=None, observer=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("address", type=str.upper)
    parser.add_argument("--seconds", type=positive, default=60)
    parser.add_argument("--scan-timeout", type=positive, default=35)
    parser.add_argument("--attempts", type=positive, default=3)
    parser.add_argument(
        "--sync-clock",
        action="store_true",
        help="Set scale date and time from this computer",
    )
    parser.add_argument(
        "--setup",
        action="store_true",
        help="Send the undocumented Android setup command. Effects unknown.",
    )
    extra = parser.add_mutually_exclusive_group()
    extra.add_argument(
        "--history-count",
        type=positive,
        default=0,
        help="Fetch this many records from index zero. Consumption unverified.",
    )
    extra.add_argument(
        "--unit", type=int, choices=(1, 2), help="Write an SDK unit code to the scale"
    )
    extra.add_argument(
        "--body", action="store_true", help="Request body mode after stable weight"
    )
    parser.add_argument(
        "--settle-ms",
        type=positive,
        default=0,
        help="Delay live entry after the initial reply, in milliseconds",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--experiment",
        action="store_true",
        help="Validate the session and request live weight",
    )
    mode.add_argument(
        "--handshake",
        action="store_true",
        help="Send the SDK session request after subscribing",
    )
    parser.add_argument(
        "--body-feedback",
        action="store_true",
        help="Send SDK progress updates during an explicit body scan",
    )
    parser.add_argument(
        "--flutter-timing",
        action="store_true",
        help="Wait for the estimated animation duration before requesting body mode",
    )
    args = parser.parse_args(argv)
    if args.flutter_timing and not args.body:
        parser.error("--flutter-timing requires --body")
    if args.body_feedback and not args.body:
        parser.error("--body-feedback requires --body")
    if (
        args.settle_ms
        or args.sync_clock
        or args.setup
        or args.history_count
        or args.unit
        or args.body
    ) and not args.experiment:
        parser.error("Session options require --experiment")
    if args.history_count > 100 or (
        args.history_count and (args.sync_clock or args.setup or args.settle_ms)
    ):
        parser.error("History requires a separate session of up to 100 records")
    ARCHIVE.mkdir(exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = ARCHIVE / f"scale-{stamp}-{uuid4().hex[:10]}.jsonl"
    with path.open("x", encoding="utf-8") as stream:
        print(path, flush=True)
        if on_open:
            on_open(path)
        recorder = Recorder(stream)

        def log(event, data=None, **fields):
            recorder(event, data, **fields)
            if observer:
                observer(event, data, **fields)

        try:
            await run(args, log)
        except asyncio.CancelledError:
            log("end", "cancelled")
            raise
        except Exception:
            log("end", "failed")
            raise
        log("end", "complete")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (BleakError, OSError) as error:
        raise SystemExit(f"Capture stopped ({type(error).__name__}): {error}") from None
