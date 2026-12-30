# Offline body composition

The [local console](console.md) runs these commands without contacting the vendor. Home Assistant does not publish these estimates. Its 15 raw segment sensors are disabled by default. No complete impedance scan has been verified on hardware.

| Input | Console option | Result |
| --- | --- | --- |
| Recorded Bluetooth session | `--inputs` | Complete measurement groups |
| Session plus profile and units | `--estimate` | Experimental local estimate |
| Flutter report JSON | `--flutter-report` | Display fields and ranges |
| Parsed native response JSON | `--report` | Reconstructed SDK calculations |

## Measurement groups

The Android bridge assembles weight and five segments at 5, 50 and 250 kHz for Flutter's `onUploadRaw` event. Run `python -m tools.console --inputs captures/FILE.jsonl` to reconstruct the measurement portions of `detail` (p3 to p18) and `resource` (15 named readings). The console labels current-weight fallbacks, stable weights and history separately. A lower-frequency update clears higher frequencies. An empty list means there was no complete group.

## Experimental local body fat estimate

Use `python -m tools.console --estimate captures/FILE.jsonl --age 42 --height-cm 170 --weight-unit kg --ohms-per-count 1` with your own profile and the recorded units. The numbers here are illustrative. One ohm per count is an unverified assumption. The estimate requires resistance in ohms at each segment. The Android field names alone cannot establish whether the raw counts represent resistance, impedance magnitude or a scaled value.

The model follows [Malavolti et al. (2003), tables 1–4](https://www.inbody.sk/dokumenty/ffm-bedogni-2003.pdf). Their eight-electrode study of 110 healthy adults aged 21–82 used the sum of **both arms, both legs and trunk**. The fitted equation uses 500 kHz. BodyPedia exposes 250 kHz as its highest band. The paper reports similarly strong associations at both frequencies but does not supply interchangeable coefficients.

1. Sum the five 250 kHz resistances in ohms. The 5 and 50 kHz bands provide consistency checks.
2. Estimate the missing 500 kHz sum by multiplying by `(42 × 906 + 68 × 1084) / (42 × 937 + 68 × 1119) ≈ 0.9681`. This is our approximation from the ratio of pooled study means. Individual variation and differences between devices remain unknown.
3. Apply the published equation `fat-free kg = 2.4 + 1.6 × height_cm² / estimated_sum_500_ohm`. Subtract fat-free mass from measured kilograms and express the difference as a percentage of weight. Age restricts use to the study range. This equation has no sex term.

The versioned result includes the percentage-point change attributable to step 2. This measures sensitivity to the approximation. The paper's 2.80 kg root mean square error applies to its own 500 kHz model. Accuracy on BodyPedia is unknown. Use for software experiments only. HA does not expose these numbers. The console skips incomplete live measurements and current-weight fallbacks and reports rejected inputs instead of clipping estimates.

For calibration, check raw units first. Pair each complete scan with a same-session reference and record which instrument produced it. Vendor agreement and accuracy against an independent reference are separate targets. Compare signed and absolute percentage-point errors on held-out sessions before changing the multiplier or coefficients. Keep personal data in ignored local storage.

## Flutter reports

The APK's Android bridge publishes the current and stable numbers separated by a pipe. It forwards positive scan percentages via `onIQFatNotify` and errors via `onIQFatErrorNotify`. In the traced screen, progress reaching 100 leads to `uploadCurrentStatistic`. The profile branch accepts numeric 1 or string "1" as sex code 1, falls back to 2, passes age and truncates parsed height to an integer. These are SDK codes. The Java method receives those fields, but its measurement maps only contain weight and segment values. The local `profile_arguments` helper models the numeric arguments for inspection. Applying any age or sex adjustment to impedance locally would require further evidence.

The `onUploadRaw` handler calls a function that prepares detail and resource, then uses the app's network client with `Index/saveData`. The success branch checks for code 200 and passes report data toward the weight detail screen. A distinct `onUpload` branch handles a serialized analysis result and references `Index/saveDataSdkFlutter`. No vendor connection is required or made by this project. The evidence supports a service dependency for the raw path. It does not establish what the service computes internally.

Use `python -m tools.console --flutter-report captures/detail.json` for a private detail model, its inner data map or a successful save envelope. The reader selects 12 numeric fields and available range pairs, keeps field IDs and analysis group references, and omits identity and location fields. It preserves the supplied numeric scale. In particular, the report's a20 is a display field. Do not apply the native integer conversion to it. Real report samples and unit conventions remain unverified.

## Native SDK reports

The ARM64 library `libnewweightsdk.so` has a separate path. Its `uploadStatistic` prepares measurements, calls `BLERPC.curl` and passes parsed response integers to `getAnalysisDataByIntValues`. Whether the current Flutter app invokes this native path remains unverified.

In that routine, body fat starts at response index 20 divided by 10,000. Above 0.10 for SDK sex code 1 or 0.18 otherwise, it subtracts 0.02 from the fraction. Fat mass follows from weight times the adjusted fraction. The transformation from raw electrode readings to that response is unresolved.

Run `python -m tools.console --report captures/response.json` with a private JSON object containing `values` (at least 65 signed 32-bit parsed response integers), `weight_kg`, `height_cm` (integer) and `sex_code` (integer). This offline report includes estimates for fat, lean mass, water, muscle, minerals, circumferences and other SDK fields. No cloud request is made. Raw BLE frames alone cannot produce this report. HA does not publish these estimates.

See [development](development.md#verify-the-android-app-analysis) for checks against the app binaries.
