# BodyPedia for Home Assistant

Experimental Bluetooth discovery and service inspection. Tested against one physical scale from Windows. Home Assistant setup on hardware and measurement decoding are unverified.

## What the scale exposes

A passive scanner received `02 01 06 05 12 20 00 40 00`. These flags and connection parameters alone cannot identify a scale. Active scanning returned a name beginning with `B_P_` followed by eight hexadecimal digits. The same name was readable through Device Name (2A00).

The observed GATT database includes Generic Access, Generic Attribute and the Nordic UART service `6e400001-b5a3-f393-e0a9-e50e24dcca9e`. Characteristic 0002 accepts writes and 0003 supports notifications. No standard weight or body composition service appeared. The integration sends no application commands.

## Use

Copy `custom_components/bodypedia` to the Home Assistant configuration directory under `custom_components`, restart Home Assistant and open Settings → Devices & services. Confirm a discovered candidate only after checking its identity. With passive proxies, enter a verified Bluetooth address manually while the scale is awake.

Press **Inspect Bluetooth services** to connect and check the profile. Download the integration diagnostics for the last successful service list. It lives in memory until reload. There are no measurement entities yet.

## Collect evidence

On a computer with Bluetooth and Python 3.12 or newer, install Bleak with `python -m pip install bleak`. From the repository root run `python tools/watch.py` and follow the wake prompts. Compare repeated wakes and verify the device name. Run `python -m tools.capture ADDRESS` with the confirmed address. Keep the scale awake. The collector checks the profile and subscribes to notifications. Raw events stay in a temporary file. Treat captures and addresses as private.

## Regression model

Run `python -m unittest discover -s tests` in a Home Assistant development environment. The virtual scale responds to wake, sleep, scan, connect, service enumeration and device-name reads. Tests control power transitions explicitly. Timings, command responses and measurement notifications need further evidence.

## Related work

- [openScale debug handler](https://github.com/oliexdev/openScale/blob/ce1b1c7c080e4be1bef40668d175a9f29fcf8959/android_app/app/src/main/java/com/health/openscale/core/bluetooth/scales/DebugGattHandler.kt) guides service inspection and selective reads. [Issue 1114](https://github.com/oliexdev/openScale/issues/1114) reports a HAMMER Body Screen TX using the BodyPedia app.
- [BLE Scale Sync adapter interface](https://github.com/KristianP26/ble-scale-sync/blob/ad8cb8aed3b9d2250e37351f326bed61fa0103a7/src/interfaces/scale-adapter.ts) separates detection and protocol handling from the Bluetooth transport.
- [Prozis Bit Scale](https://github.com/antomanc/simple-prozis-bit-scale) shares the UART UUIDs. Its commands remain unverified on BodyPedia.
