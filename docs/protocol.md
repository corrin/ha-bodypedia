# BodyPedia Bluetooth protocol

These notes distinguish observations on one physical scale from behaviour inferred from the [Android app](https://thebodypedia.com/pages/download-app). See the [console guide](console.md) to reproduce a session.

## Discovery and services

A passive scanner received `02 01 06 05 12 20 00 40 00`. These flags and connection parameters alone cannot identify a scale. Active scanning returned a name beginning with `B_P_` followed by eight hexadecimal digits. The same name was readable through Device Name (2A00).

The observed GATT database includes Generic Access, Generic Attribute and the Nordic UART service `6e400001-b5a3-f393-e0a9-e50e24dcca9e`. Characteristic 0002 accepts writes and 0003 supports notifications. No standard weight or body composition service appeared.

None of four service discoveries exposed Battery Service (180F) or Battery Level (2A19). The recorded advertisements contain no manufacturer or service data. No battery field is identified in the weight or impedance frames.

## Session startup

The Android bridge starts a session before synchronizing the clock. The collector subscribes first, checks both device names and waits for a checksum-valid reply with a matching serial at each startup step. Notifications can arrive before Windows acknowledges a write.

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

### Hardware observations

- The first ten-byte reply contained four serial bytes matching the advertised suffix. The final information byte was 7. Its meaning is unknown.
- Without clock sync, both immediate and 500 ms delayed live entry received write acknowledgements but no application reply within two seconds. Neither reached the weight request. Android requests write type 1, while the observed characteristic advertises write with response.
- With clock sync, hello, date, time and live entry produced identical valid replies. Weight followed. No clock readback was performed. Whether both clock writes are necessary remains open.

## Frame layouts

Offsets are zero-based. The SDK checks a leading AA, a trailing 55 and the XOR checksum before the trailer. It groups three notifications for live frames and five for offline records. The collector finds valid 30-byte live frames across arbitrary notification boundaries. It keeps the original bytes even if decoding fails.

* Weight types 1 and 2 carry state at byte 2 and signed big-endian 32-bit fields at offsets 3, 7 and 11 for filtering, current and stable weight. Divide both weights by ten. Byte 15 carries net weight state.
* Type 5 carries a frequency code at offset 3 and unsigned 16-bit fields at 8, 10, 12, 14 and 24 for left hand, right hand, left leg, right leg and trunk. Bytes 26 and 27 indicate progress and state.
* Offline type 8 spans 50 bytes. Offsets 2–7 hold the year since 2000, month, day, hour, minute and second. Divide the big-endian integer at offset 8 by ten. Three five-segment groups begin at offsets 12, 22 and 32. The app passes a count to the history reader and waits for each record before requesting the next. Whether retrieval consumes a record is unverified.

## Scan status

For type 5 frames the SDK ignores frequency code 1 at step zero. Codes 1, 5 and 8 add 0, 5 and 10 respectively to the step. Progress is `floor(100 × (offset + step) / 15)`. The SDK suppresses unchanged steps within a band and clears higher bands when a lower one arrives. Positive progress sends `06 03` with the percentage and big-endian 12032. The experimental sender queues writes on the active connection and stops feedback on invalid frames or scan errors. It accepts steps 0 through 5.

The SDK checks all five segments at 100%. Each value must strictly decrease from 5 to 50 to 250 kHz. SDK validation code 1 covers a missing early band or a failed comparison. Code 2 covers a missing final band. These local checks are separate from device status bytes. The console exports live inputs only after completion and validation.

### Hardware observations

| [Console mode](console.md#record-a-session) | Pending frames | First pending frame to status 245 |
| --- | ---: | ---: |
| 5, no explicit body request | 26 | 2.73 s |
| 10, delayed request with feedback enabled | 26 | 2.63 s |

In mode 10 the request followed the first stable frame by 2.505 s. Both the request and its parameter received write acknowledgements. All segment values remained zero. Status 245 arrived before the first keepalive. Neither run reached positive progress, so feedback remains untested on hardware. The similar intervals suggest a timeout. The trigger and meaning of 245 are unknown.

### App behaviour

In the Flutter screen with the weight debug messages, a positive second field of `weightNotify` triggers a controller reset and forward animation. Its 500 ms controller reverses on the first two completions, advances on dismissal and calls body mode on the third completion. Five uninterrupted animation legs imply 2.5 s. Scheduling, repeated notifications, other screens and cancellations can change the elapsed time. The experiment uses a single delay starting from the stable reading.

Flutter calls `setBodyMode` with currType 5, currMode 1, zkj 0 and frequencyNum 3. Android retains currType, checks the other arguments and calls `BLEDevice.p()`. Its success callback invokes `q(0, 8960)`, giving parameter bytes `00 23 00`. The SDK can reissue body mode on state bytes above 240. One Flutter handler displays a posture warning when progress is strictly between 40 and 90 percent. That branch does not identify a specific cause at 0%.

See [body composition](composition.md) for the downstream report paths.

## Compatibility

The [FCC report](https://fcc.report/FCC-ID/2A7GJ-LM/5948075.pdf#page=1) lists LightMove Technology SZ for LM-S001 through LM-S004. [openScale issue 1114](https://github.com/oliexdev/openScale/issues/1114) reports a HAMMER Body Screen TX using the BodyPedia app. [Prozis Bit Scale](https://github.com/antomanc/simple-prozis-bit-scale) shares the UART UUIDs. None of these similarities establishes command compatibility.
