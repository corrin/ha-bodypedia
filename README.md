# BodyPedia for Home Assistant

Experimental Home Assistant integration, Python library and local test console. A physical scale on Windows confirmed discovery, the UART profile, session startup with clock sync and one stable weight matching the display. Valid impedance values, history, composition and direct HA hardware operation remain unverified. Treat app-derived interpretations as hypotheses.

## What the scale exposes

A passive scanner received `02 01 06 05 12 20 00 40 00`. These flags and connection parameters alone cannot identify a scale. Active scanning returned a name beginning with `B_P_` followed by eight hexadecimal digits. The same name was readable through Device Name (2A00).

The observed GATT database includes Generic Access, Generic Attribute and the Nordic UART service `6e400001-b5a3-f393-e0a9-e50e24dcca9e`. Characteristic 0002 accepts writes and 0003 supports notifications. No standard weight or body composition service appeared.

## Use

Copy `custom_components/bodypedia` to the Home Assistant configuration directory under `custom_components`, restart Home Assistant and open Settings → Devices & services. Confirm a discovered candidate only after checking its identity. With passive proxies, enter a verified Bluetooth address manually while the scale is awake.

**Inspect Bluetooth services** checks the profile without application writes. For the startup sequence that worked on Windows, enable **Set scale clock before measuring**, then press **Measure weight** while the scale is awake. This writes the HA local date and time before entering live mode. HA stops listening after a positive stable value. **Measure on wake** enables automatic attempts after a gap of over 30 seconds between advertisements. Both switches start off on every reload. HA does not change units, request history or send a body-mode command.

The integration exposes session status, live and last stable numbers in unverified SDK units, and 15 raw segment sensors disabled by default. HA can record sensor states. Diagnostic downloads contain services and session summaries. Use the local console for packet logging. Keep a single Bluetooth client active during tests.

## Local console

From the checkout with Python 3.12+ and Bleak installed, run `python -m tools.console`. Use `--list` for a read-only summary. Select **D** to inspect events or **R** to store a displayed reading in a separate private file. Delta subtracts the display number from the decoded number without unit conversion. It stays blank unless there is exactly one distinct positive stable number and a display reference.

Record the displayed number and unit for each run. Prefix approximate readings with `~` to exclude them from comparisons. Include display behaviour in the optional note shown under **D**. Repeat with a different load before assigning units. Change one startup option at a time. Clock sync changes device time, setup has unknown persistent effects and reading history may consume records. The console requires confirmation for these operations and body mode. It never escalates automatically.

## Collect evidence

On a computer with Bluetooth and Python 3.12 or newer, install Bleak with `python -m pip install bleak`. From the repository root run `python tools/watch.py` and follow the wake prompts. Compare repeated wakes and verify the device name. Run `python -m tools.capture ADDRESS` with the confirmed address. Keep the scale awake. The collector checks the profile and subscribes to notifications.

Each run prints its private JSONL path under `captures/` before scanning. It flushes each event with a sequence number, Unix timestamp, monotonic elapsed nanoseconds and attempt number. The record includes matching advertisements seen during discovery, GATT operations, packet bytes, disconnects and errors. A missing end event can indicate an interrupted run. Keep these files local because they may include identifiers and health data.

The collector records application events during one run. It stops after a completed session or exhausted retries. Defaults are three attempts, 35 seconds per scan and up to 60 seconds listening after subscription. Use `--attempts`, `--scan-timeout` and `--seconds` to adjust these limits.

### Session startup

The [manufacturer's Android download](https://thebodypedia.com/pages/download-app) contains a WeightSdk2Plugin bridge. Its connection callback sends a session request before clock synchronization. The collector's optional `--handshake` flag sends only that initial request after profile checks and notification subscription. Each connection attempt uses fresh request bytes. A Bluetooth write acknowledgement alone does not establish that the scale accepted the session.

One physical scale returned a valid ten-byte reply approximately 26 ms after the first request. The four serial bytes matched its advertised name suffix. The notification reached the collector before Windows acknowledged the write. The last information byte was 7. Its meaning is unconfirmed.

### One live experiment

Run `python -m tools.capture ADDRESS --experiment --sync-clock --scan-timeout 90 --seconds 60` (console mode 5) before waking the scale if setting its local date and time is acceptable. Omit `--sync-clock` to skip both writes. Put an object on it and note the displayed value and unit. The collector checks both names and waits for a checksum-valid reply with the matching serial at each session step. An early notification counts even if the write is still pending. Discovery may retry, but command transmission is limited to one connection.

The experiment skips the undocumented setup operation unless `--setup` is supplied. Look for `experiment_summary` in the local recording. The stable count counts frames with positive stable values. A single weigh-in can produce repeated frames. The console keeps recording after stabilization to observe the scan and shutdown.

With clock sync enabled, the scale sent identical valid replies at hello, date, time and live entry. No clock readback was performed. The weight request produced seven frames with the same stable number even as the current number changed. All 128 stream frames reassembled without dropped bytes. The scan remained at zero progress for 26 frames and then sent error 245 repeatedly before a keepalive timed out. Its meaning is unresolved. The scale began this scan without an explicit body-mode command. Frequency code 1 with zero progress is ignored by the SDK and classified as pending here.

On hardware, immediate and 500 ms delayed live entry received GATT write acknowledgements after about 41 ms and 19 ms respectively. Neither received an application reply within the SDK's two-second window. Both stopped before requesting weight. The app requests Android write type 1, while the observed characteristic advertises write with response. This is another possible difference.

### Body-mode experiment

Console mode 7 uses the clock-synced weight sequence. It sends one body request when the first positive stable weight arrives and sends the parameter after the write acknowledgement. The Android `setBodyMode` handler calls `BLEDevice.p()`, whose success callback invokes `q(0, 8960)`. This produces parameter bytes `00 23 00`. The exact trigger in Flutter and the meaning of the parameter remain unverified. The SDK can reissue body mode on error. The experiment omits automatic repeats to distinguish the first response.

Compare the display progress with the first nonzero progress frame, the frequency sequence, and any error code. A complete set of three bands permits reconstruction of the app's measurement inputs. It cannot establish the body fat calculation on its own.

### Android SDK protocol notes

These are logical command bytes before transport encoding. The table follows the Android Bluetooth callbacks in `com.xxq.weightsdk.BLEDevice` and the Flutter bridge. The experiment column describes `--experiment` without additional flags.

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

## Body composition

The Android bridge assembles weight and five segments at 5, 50 and 250 kHz for Flutter's `onUploadRaw` event. Run `python -m tools.console --inputs captures/FILE.jsonl` to reconstruct the measurement portions of `detail` (p3 to p18) and `resource` (15 named readings). The console labels current-weight fallbacks, stable weights and history separately. A lower-frequency update clears higher frequencies. An empty list means there was no complete group. This operation stays offline.

The APK verifier checks for the 15 named readings, two map names and three method names in both the Android DEX and Flutter ARM64 binary. Flutter also contains a versioned upload marker. There is a separate path in the bundled ARM64 library `libnewweightsdk.so`. Its `uploadStatistic` prepares measurements, calls `BLERPC.curl` and passes parsed response integers to `getAnalysisDataByIntValues`. String matches cannot establish whether the current Flutter app invokes this native path.

In that routine, body fat starts at response index 20 divided by 10,000. Above 0.10 for SDK sex code 1 or 0.18 otherwise, it subtracts 0.02 from the fraction. Fat mass follows from weight times the adjusted fraction. The transformation from raw electrode readings to that response is unresolved.

Run `python -m tools.console --report captures/response.json` with a private JSON object containing `values` (at least 65 signed 32-bit parsed response integers), `weight_kg`, `height_cm` (integer) and `sex_code` (integer). This offline report includes estimates for fat, lean mass, water, muscle, minerals, circumferences and other SDK fields. No cloud request is made. Raw BLE frames alone cannot produce this report. HA does not publish these estimates.

To compare Python with a bounded section of the native arithmetic, run `uv run --no-project --with unicorn --with pyelftools python -m tools.verify_native PATH_TO_APK`. The verifier pins the [manufacturer's bodypedia1110.apk](https://www.lightmove.tech/download/bodypedia1110.apk) to SHA-256 `f68e782606d03a9cc367233163d4f83af0fea1b100d9b0919b1f2adc1e297bf3`. It checks 19 intermediate values across 120 synthetic inputs. This checks arithmetic only. Field names, units, agreement with current app reports and accuracy on people remain unverified.

## Regression model

Run `python -m unittest discover -s tests` with Bleak installed. The virtual scale tracks wake, sleep, connection, notification subscription and session state. It builds the initial reply from its own identity. Both notification orders relative to write completion have been observed on Windows and are covered by tests. Without clock sync the default model acknowledges the live write without sending a notification. Tests can opt into a hypothetical successful unsynced reply. The model does not replay captures.

The virtual scale accepts live entry after a date and time sequence in the same connection. This models the observed difference between sessions. More trials are needed to establish whether both writes are necessary. Tests can set a load in tenths and receive generated weight notifications.

Use `python -m tests.ha_smoke` in a Home Assistant Core development environment to exercise entity creation, inspection, live timeout and clock-synced weight collection with virtual Bluetooth. Build the standalone `bodypedia_ble` library with `uv build --wheel`. The wheel and HA component share the same protocol sources.

## Related work

- [openScale debug handler](https://github.com/oliexdev/openScale/blob/ce1b1c7c080e4be1bef40668d175a9f29fcf8959/android_app/app/src/main/java/com/health/openscale/core/bluetooth/scales/DebugGattHandler.kt) guides service inspection and selective reads. [Issue 1114](https://github.com/oliexdev/openScale/issues/1114) reports a HAMMER Body Screen TX using the BodyPedia app.
- [BLE Scale Sync adapter interface](https://github.com/KristianP26/ble-scale-sync/blob/ad8cb8aed3b9d2250e37351f326bed61fa0103a7/src/interfaces/scale-adapter.ts) separates detection and protocol handling from the Bluetooth transport.
- [Prozis Bit Scale](https://github.com/antomanc/simple-prozis-bit-scale) shares the UART UUIDs. Its commands remain unverified on BodyPedia.
