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

One physical scale returned a valid ten-byte reply approximately 26 ms after the first request. The four serial bytes matched its advertised name suffix. The notification reached the collector before Windows acknowledged the write. The last information byte was 7. Its meaning is unconfirmed.

### One live experiment

Run `python -m tools.capture ADDRESS --experiment --scan-timeout 90 --seconds 60` before waking the scale. Put an object on it and note the displayed value and unit. The collector checks both names and waits for a checksum-valid reply with the matching serial at each session step. An early notification counts even if the write is still pending. Discovery may retry, but command transmission is limited to one connection.

The experiment skips the clock writes and an undocumented setup operation. Look for `experiment_summary` in the local recording. The stable count is a count of frames with positive stable values, not a count of weigh-ins. Values remain in SDK display units until checked against the scale.

On hardware, immediate live entry received a GATT write acknowledgement after 41 ms but no application reply within the SDK's two-second window. The collector stopped before requesting weight. Use `--experiment --settle-ms 500` to test whether spacing the requests helps without changing the clock. This delay is an experimental variable. The app requests Android write type 1, while the observed characteristic advertises write with response. This is another possible difference.

### Android SDK protocol notes

These are logical command bytes before transport encoding. Only the initial exchange has been checked against hardware. The table follows the Android Bluetooth callbacks in `com.xxq.weightsdk.BLEDevice` and the Flutter bridge.

| Request | SDK behaviour | Experiment |
| --- | --- | --- |
| `09 01` | Start a session with three fresh bytes. Expect a ten-byte reply with AA BB at offsets 5 and 6. | Send once |
| `08 01`, `08 02` | Set calendar date and time | Skip |
| `09 02` | Enter live mode. The SDK repeats this request when either direction has been idle for about five seconds. | Await entry reply, then maintain for the bounded listening period |
| `06 02` | Setup between entering live mode and requesting weight. Persistent effects unknown. | Skip |
| `01 00` | Request weight after setup | Send once after live entry |
| `05 02`, `06 03` | Body mode and associated parameter | Skip |
| `07 01` | Switch displayed units | Skip |
| `09 03`, `09 04` | Leave live mode, then request offline records by zero-based index | Skip |

The SDK checks a leading AA, a trailing 55 and the XOR checksum before the trailer. It groups three notifications for live frames and five for offline records. The collector finds valid 30-byte live frames across arbitrary notification boundaries. It keeps the original bytes even if decoding fails.

* Weight types 1 and 2 carry state at byte 2 and signed big-endian 32-bit fields at offsets 3, 7 and 11 for filtering, current and stable weight. Divide both weights by ten. Byte 15 carries net weight state.
* Type 5 carries a frequency code at offset 3 and unsigned 16-bit fields at 8, 10, 12, 14 and 24 for left hand, right hand, left leg, right leg and trunk. Bytes 26 and 27 indicate progress and state. The app builds an upload payload from three sets of readings plus weight. This does not establish a local body composition formula.
* Offline type 8 spans 50 bytes. Offsets 2–7 hold the year since 2000, month, day, hour, minute and second. Divide the big-endian integer at offset 8 by ten. Three five-segment groups begin at offsets 12, 22 and 32. The app passes a count to the history reader and waits for each record before requesting the next. Whether retrieval consumes a record is unverified.

## Regression model

Run `python -m unittest discover -s tests` with Bleak installed. The virtual scale tracks wake, sleep, connection, notification subscription and session state. It builds the initial reply from its own identity and responds before write completion. The default model acknowledges the live write without sending a notification, as observed. Tests can opt into a hypothetical successful live reply to exercise subsequent control flow. The model does not invent measurements.

## Related work

- [openScale debug handler](https://github.com/oliexdev/openScale/blob/ce1b1c7c080e4be1bef40668d175a9f29fcf8959/android_app/app/src/main/java/com/health/openscale/core/bluetooth/scales/DebugGattHandler.kt) guides service inspection and selective reads. [Issue 1114](https://github.com/oliexdev/openScale/issues/1114) reports a HAMMER Body Screen TX using the BodyPedia app.
- [BLE Scale Sync adapter interface](https://github.com/KristianP26/ble-scale-sync/blob/ad8cb8aed3b9d2250e37351f326bed61fa0103a7/src/interfaces/scale-adapter.ts) separates detection and protocol handling from the Bluetooth transport.
- [Prozis Bit Scale](https://github.com/antomanc/simple-prozis-bit-scale) shares the UART UUIDs. Its commands remain unverified on BodyPedia.
