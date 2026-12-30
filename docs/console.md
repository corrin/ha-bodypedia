# Test console and troubleshooting

Use a Bluetooth-capable computer with Python 3.12 or newer. Run commands from the repository root in a virtual environment. Stop other collectors and disable automatic measurement in Home Assistant before testing.

## Identify the scale

```sh
python -m pip install bleak
python tools/watch.py
```

Follow the wake prompts. Check that the same address appears with repeated wakes. Active scanning can reveal a name starting with `B_P_` followed by eight hexadecimal digits. A passive advertisement alone cannot identify the scale. Use only a verified address in place of `ADDRESS` below.

## Record a session

```sh
python -m tools.console --address ADDRESS
```

Start with mode 1. Select one experiment per run and wake the scale when scanning starts. The console asks for confirmation for modes 5–10. **Modes 5–7, 9 and 10 set the scale's clock.** Follow the [scale manual](https://manuals.plus/bodypedia/lm-s001-body-scale-manual.pdf) before attempting impedance measurements.

| Mode | What it does |
| --- | --- |
| 1 | Check services and subscribe to notifications without application commands |
| 2 | Send the initial session request only |
| 3 / 4 | Request live weight without clock sync, immediately or after 500 ms |
| 5 | Sync the clock and request live weight |
| 6 | Also send the Android setup command, whose persistent effects are unknown |
| 7 | Request body mode immediately after stable weight |
| 8 | Request the first offline record. Reading it may consume it |
| 9 | As mode 7, with progress feedback |
| 10 | As mode 9, with an estimated 2.5 s delay before body mode |

Modes 7, 9 and 10 omit setup and automatic body retries. Mode 10 requires the positive stable reading to remain unchanged. A zero reading or loss of frame alignment cancels the pending request until stability returns.

## Review recordings

Run `python -m tools.console --list` for a read-only summary. In the interactive console, use **D** for event details and **R** to save the displayed value, unit and optional note beside a recording.

- **Delta** subtracts the display value from the decoded value without converting units. It requires exactly one distinct positive stable value and an exact reference. Prefix approximate readings with `~` to exclude them.
- **Live** shows the configured delay before live entry. **Body** measures time from the first stable reading to the body request. **Peak** shows maximum scan progress.
- The collector continues after a stable reading. Repeated stable frames can represent one weighing. A later scan error or timeout can coexist with a valid weight.

**Keep `captures/` private.** Each JSONL file can contain identifiers and health data. The collector flushes each event with a sequence number, Unix timestamp, monotonic elapsed nanoseconds and attempt number. Check `experiment_summary` and the final `end` event. An absent ending can indicate interruption. Home Assistant diagnostics provide service and session summaries only.

## Troubleshooting

**No live weight.** Check that only one client is connecting. Compare modes 3 and 5 if changing the clock is acceptable. A Bluetooth write acknowledgement alone cannot confirm live entry. See [session findings](protocol.md#session-startup).

**Scan stuck at 0%.** Stop all collectors and compare a standalone measurement. The [LM-S001 manual, pages 7–9](https://manuals.plus/bodypedia/lm-s001-body-scale-manual.pdf#page=7) describes connecting the app after the test. Stand barefoot on a level surface with handles docked until the weight stops flashing. Then pull both handles, wrap palms around the lower electrodes and place thumbs on top. Keep arms away from the torso and thighs apart.

Check the [hand and foot indicators](https://manuals.plus/bodypedia/lm-s001-body-scale-manual.pdf#page=5) while holding both handles on the scale. An image taken after stepping off cannot establish contact during the scan. [BodyPedia's contact guidance](https://thebodypedia.com/pages/how-to-measure-body-composition-accurately) recommends wiping dry palms and soles with a damp tissue or towel.

If the official app also stalls, check whether it received a live weight. Record any app error and whether the display stays on after stepping off. A shared symptom makes a collector-specific cause less likely. Neither the displayed percentage nor a generic ERR identifies [Bluetooth status 245](protocol.md#scan-status).

## Scripted capture

The command-line flags select operations directly. The first command listens only. The second sets the clock and requests weight.

```sh
python -m tools.capture ADDRESS
python -m tools.capture ADDRESS --experiment --sync-clock --scan-timeout 90 --seconds 60
```

Defaults are three attempts, 35 seconds per scan and 60 seconds listening. Adjust with `--attempts`, `--scan-timeout` and `--seconds`. Discovery may retry. An experiment sends commands on only one connection. Use `--handshake` alone for mode 2 or add `--body --body-feedback --flutter-timing` to the second command for mode 10. See `python -m tools.capture --help` for all options.
