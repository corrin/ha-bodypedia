# BodyPedia for Home Assistant

Experimental Home Assistant integration, Python library and local test console. A physical scale on Windows confirmed discovery, the UART profile, session startup with clock sync and one stable weight matching the display. Valid impedance values, history, composition and direct HA hardware operation remain unverified. Treat app-derived interpretations as hypotheses.

## What the scale exposes

A passive scanner received `02 01 06 05 12 20 00 40 00`. These flags and connection parameters alone cannot identify a scale. Active scanning returned a name beginning with `B_P_` followed by eight hexadecimal digits. The same name was readable through Device Name (2A00).

The observed GATT database includes Generic Access, Generic Attribute and the Nordic UART service `6e400001-b5a3-f393-e0a9-e50e24dcca9e`. Characteristic 0002 accepts writes and 0003 supports notifications. No standard weight or body composition service appeared.

None of four service discoveries exposed Battery Service (180F) or Battery Level (2A19). The recorded advertisements contain no manufacturer or service data. No battery field is identified in the weight or impedance frames. Advertising TX power and RSSI are radio measurements. Neither indicates remaining battery charge.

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

The console offers three controlled variations after clock sync and a positive stable weight. They require confirmation. Follow the device manual for use of the impedance function. None of these tests is part of the automatic HA session.

| Mode | Body request | Progress writes |
| --- | --- | --- |
| 7 | Immediate | Off |
| 9 | Immediate | On |
| 10 | Estimated 2.5 s Flutter delay | On |

Mode 10 corresponds to `--experiment --sync-clock --body --body-feedback --flutter-timing`. Compare modes 9 and 10 to isolate timing, or 7 and 9 to isolate feedback. The delay requires an unchanged positive stable reading. A zero stable reading or loss of frame alignment cancels the pending trigger until stability returns. Record the displayed weight, progress, first error or shutdown, then inspect the local event log. These tests omit the undocumented setup operation and automatic body retries.

In the Flutter screen with the weight debug messages, a positive second field of `weightNotify` triggers a controller reset and forward animation. Its 500 ms controller reverses on the first two completions, advances on dismissal and calls body mode on the third completion. Five uninterrupted animation legs imply 2.5 s. Scheduling, repeated notifications, other screens and cancellations can change the elapsed time. The experiment uses a single delay starting from the stable reading.

Flutter calls `setBodyMode` with currType 5, currMode 1, zkj 0 and frequencyNum 3. Android retains currType, checks the other arguments and calls `BLEDevice.p()`. Its success callback invokes `q(0, 8960)`, giving parameter bytes `00 23 00`. The SDK can reissue body mode on state bytes above 240. Error 245 remains unidentified. One Flutter handler displays a posture warning when progress is strictly between 40 and 90 percent. That branch does not identify a specific cause at 0%.

For type 5 frames the SDK ignores frequency code 1 at step zero. Codes 1, 5 and 8 add 0, 5 and 10 respectively to the step. Progress is the integer part of that sum divided by 15 and multiplied by 100. The SDK suppresses unchanged steps within a band and clears higher bands when a lower one arrives. Positive progress sends `06 03` with the percentage and big-endian 12032. The experimental sender queues writes on the active connection and stops feedback on invalid frames or scan errors. It accepts steps 0 through 5.

The SDK checks all five segments at 100%. Each value must strictly decrease from 5 to 50 to 250 kHz. SDK validation code 1 covers a missing early band or a failed comparison. Code 2 covers a missing final band. These local checks are separate from device status bytes. The console exports live inputs only after completion and validation.

In a hardware run of mode 10 the body request followed the first stable frame by 2.505 s. Both the body request and initial parameter received GATT acknowledgements. All 26 pending frames had zero progress and zero electrode values. Error 245 appeared before the first keepalive. No positive progress occurred, so this run could not test progress writes.

In both connected runs, the first 245 followed 26 zero-progress frames. From the first such frame to the first error, the collector measured 2.73 s without the explicit body request and 2.63 s with the request and parameter. No commands were sent during either interval. This is consistent with a repeatable timeout. The trigger and the meaning of 245 remain unknown.

For a 0% stall, compare a standalone scan with the collector stopped. The [LM-S001 manual, pages 7–9](https://manuals.plus/bodypedia/lm-s001-body-scale-manual.pdf#page=7) describes connecting the app after the test. Stand barefoot on a level surface with handles docked until the weight stops flashing (about three seconds). Then pull both handles, wrap palms around the lower electrodes and place thumbs on top. Keep arms away from the torso and thighs apart.

On the [LM-S001 display](https://manuals.plus/bodypedia/lm-s001-body-scale-manual.pdf#page=5), check the hand and foot contact indicators separately while the scan is pending. Record which stay lit, whether the Bluetooth icon is off and whether progress starts. A missing indicator narrows the contact problem to one electrode group. Both indicators lit with a persistent stall leaves the cause open. Neither the display's generic ERR message nor the app's posture warning establishes the meaning of BLE code 245. See [BodyPedia's preparation guidance](https://thebodypedia.com/en-cn/pages/how-to-measure-body-composition-accurately) for dry skin and contact checks.

The [FCC report](https://fcc.report/FCC-ID/2A7GJ-LM/5948075.pdf#page=1) lists LightMove Technology SZ as manufacturer for BodyPedia LM-S001 through LM-S004. Protocol compatibility across models is unverified. The [Fitdays/Lefu eight-electrode study](https://github.com/dandwhelan/fitdays-lefu-scale) illustrates why weight alone cannot verify scan setup. Its scale requires a profile during weighing to start impedance measurement. It uses service FFB0 and two frequencies. There is no evidence that BodyPedia requires the same commands.

The console's **Live** column shows configured delay before live entry. **Body** shows elapsed time from the first stable reading to the body command. **Peak** shows the highest decoded scan percentage. A scan error can coexist with a valid weight and a later transport timeout.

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

### Experimental local body fat estimate

Use `python -m tools.console --estimate captures/FILE.jsonl --age 42 --height-cm 170 --weight-unit kg --ohms-per-count 1` with your own profile and the recorded units. The numbers here are illustrative. One ohm per count is an unverified assumption. The estimate requires resistance in ohms at each segment. The Android field names alone cannot establish whether the raw counts represent resistance, impedance magnitude or a scaled value.

The model follows [Malavolti et al. (2003), tables 1–4](https://www.inbody.sk/dokumenty/ffm-bedogni-2003.pdf). Their eight-electrode study of 110 healthy adults aged 21–82 used the sum of **both arms, both legs and trunk**. The fitted equation uses 500 kHz. BodyPedia exposes 250 kHz as its highest band. The paper reports similarly strong associations at both frequencies but does not supply interchangeable coefficients.

1. Sum the five 250 kHz resistances in ohms. The 5 and 50 kHz bands provide consistency checks.
2. Estimate the missing 500 kHz sum by multiplying by `(42 × 906 + 68 × 1084) / (42 × 937 + 68 × 1119) ≈ 0.9681`. This is our approximation from the ratio of pooled study means. Individual variation and differences between devices remain unknown.
3. Apply the published equation `fat-free kg = 2.4 + 1.6 × height_cm² / estimated_sum_500_ohm`. Subtract fat-free mass from measured kilograms and express the difference as a percentage of weight. Age restricts use to the study range. This equation has no sex term.

The versioned result includes the percentage-point change attributable to step 2. This is a sensitivity check, not a confidence interval. The paper's 2.80 kg root mean square error applies to its own 500 kHz model. Accuracy on BodyPedia is unknown. Use for software experiments only. HA does not expose these numbers. The console skips incomplete live measurements and current-weight fallbacks and reports rejected inputs instead of clipping estimates.

For calibration, check raw units first. Pair each complete scan with a same-session reference and record which instrument produced it. Vendor agreement and accuracy against an independent reference are separate targets. Compare signed and absolute percentage-point errors on held-out sessions before changing the multiplier or coefficients. Keep personal data in ignored local storage.

### Flutter path

The APK's Android bridge publishes the current and stable numbers separated by a pipe. It forwards positive scan percentages via `onIQFatNotify` and errors via `onIQFatErrorNotify`. In the traced screen, progress reaching 100 leads to `uploadCurrentStatistic`. The profile branch accepts numeric 1 or string "1" as sex code 1, falls back to 2, passes age and truncates parsed height to an integer. These are SDK codes. The Java method receives those fields, but its measurement maps only contain weight and segment values. The local `profile_arguments` helper models the numeric arguments for inspection. Applying any age or sex adjustment to impedance locally would require further evidence.

The `onUploadRaw` handler calls a function that prepares detail and resource, then uses the app's network client with `Index/saveData`. The success branch checks for code 200 and passes report data toward the weight detail screen. A distinct `onUpload` branch handles a serialized analysis result and references `Index/saveDataSdkFlutter`. No vendor connection is required or made by this project. The evidence supports a service dependency for the raw path. It does not establish what the service computes internally.

Use `python -m tools.console --flutter-report captures/detail.json` for a private detail model, its inner data map or a successful save envelope. The reader selects 12 numeric fields and available range pairs, keeps field IDs and analysis group references, and omits identity and location fields. It preserves the supplied numeric scale. In particular, the report's a20 is a display field. Do not apply the native integer conversion to it. Real report samples and unit conventions remain unverified.

For a reproducible static check, generate a local object pool using [Blutter](https://github.com/worawit/blutter/tree/4a60ac648bf448c5a7596437243bcd0b9376fdf0) on the APK's ARM64 libraries (Dart 3.10.4). Run `uv run --no-project --with unicorn --with pyelftools python -m tools.verify_flutter PATH_TO_APK PATH_TO_PP_TXT`. Keep generated files outside the repository. The check matches ARM64 object loads, branch destinations, controller constants, method arguments and report field references in this particular build. It cannot validate runtime timing or server responses.

### Bundled native path

The ARM64 library `libnewweightsdk.so` has a separate path. Its `uploadStatistic` prepares measurements, calls `BLERPC.curl` and passes parsed response integers to `getAnalysisDataByIntValues`. Whether the current Flutter app invokes this native path remains unverified.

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
