# BodyPedia for Home Assistant

Experimental Bluetooth discovery and service inspection. Tested against one physical scale from Windows. Home Assistant setup on hardware and measurement decoding are unverified.

## What the scale exposes

A passive scanner received `02 01 06 05 12 20 00 40 00`. These flags and connection parameters alone cannot identify a scale. Active scanning returned a name beginning with `B_P_` followed by eight hexadecimal digits. The same name was readable through Device Name (2A00).

The observed GATT database includes Generic Access, Generic Attribute and the Nordic UART service `6e400001-b5a3-f393-e0a9-e50e24dcca9e`. Characteristic 0002 accepts writes and 0003 supports notifications. No standard weight or body composition service appeared. The integration sends no application commands.

## Use

Copy `custom_components/bodypedia` to the Home Assistant configuration directory under `custom_components`, restart Home Assistant and open Settings → Devices & services. Confirm a discovered candidate only after checking its identity. With passive proxies, enter a verified Bluetooth address manually while the scale is awake.

Press **Inspect Bluetooth services** to connect and check the profile. Download the integration diagnostics for the last successful service list. It lives in memory until reload. There are no measurement entities yet.

## Collect evidence

On a computer with Bluetooth and Python 3.12 or newer, install Bleak with `python -m pip install bleak`. From the repository root run `python tools/watch.py` and follow the wake prompts. Compare repeated wakes and verify the device name. Run `python -m tools.capture ADDRESS` with the confirmed address. Keep the scale awake. The collector checks the profile and subscribes to notifications.

Each run prints its private JSONL path under `captures/` before scanning. It flushes each event with a sequence number, Unix timestamp, monotonic elapsed nanoseconds and attempt number. The record includes matching advertisements seen during discovery, GATT operations, packet bytes, disconnects and errors. A missing end event can indicate an interrupted run. Keep these files local because they may include identifiers and health data.

The collector records application events during one run. It stops after a completed session or exhausted retries. Defaults are three attempts, 35 seconds per scan and up to 60 seconds listening after subscription. Use `--attempts`, `--scan-timeout` and `--seconds` to adjust these limits.

### Session startup

The [manufacturer's Android download](https://thebodypedia.com/pages/download-app) contains a WeightSdk2Plugin bridge. Its connection callback sends a session request before clock synchronization. The collector's optional `--handshake` flag sends only that initial request after profile checks and notification subscription. Each connection attempt uses fresh request bytes. A Bluetooth write acknowledgement alone does not establish that the scale accepted the session.

The SDK's decoded weight messages have type 1 or 2. A signed state byte precedes three big-endian 32-bit values for filtering, current weight and stable weight. The SDK divides both weight values by ten. Byte 15 carries net weight state. The field parser expects a decoded message, not an arbitrary notification fragment. Hardware confirmation of the request, units and readings is pending.

## Regression model

Run `python -m unittest discover -s tests` in a Home Assistant development environment. The virtual scale responds to wake, sleep, scan, connect, service enumeration and device-name reads. Tests control power transitions explicitly. Timings, command responses and measurement notifications need further evidence.

## Related work

- [openScale debug handler](https://github.com/oliexdev/openScale/blob/ce1b1c7c080e4be1bef40668d175a9f29fcf8959/android_app/app/src/main/java/com/health/openscale/core/bluetooth/scales/DebugGattHandler.kt) guides service inspection and selective reads. [Issue 1114](https://github.com/oliexdev/openScale/issues/1114) reports a HAMMER Body Screen TX using the BodyPedia app.
- [BLE Scale Sync adapter interface](https://github.com/KristianP26/ble-scale-sync/blob/ad8cb8aed3b9d2250e37351f326bed61fa0103a7/src/interfaces/scale-adapter.ts) separates detection and protocol handling from the Bluetooth transport.
- [Prozis Bit Scale](https://github.com/antomanc/simple-prozis-bit-scale) shares the UART UUIDs. Its commands remain unverified on BodyPedia.
