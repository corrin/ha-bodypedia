# Development

From the repository root, use Python 3.12 or newer with Bleak installed. Keep private recordings, measurements, device identifiers, APKs and extracted vendor code out of Git. See [AGENTS.md](https://github.com/corrin/ha-bodypedia/blob/main/AGENTS.md) for repository conventions.

## Run the tests

```sh
python -m pip install bleak
python -m unittest discover -s tests
```

The [virtual scale](https://github.com/corrin/ha-bodypedia/blob/main/tests/virtual_scale.py) generates replies from its identity, connection state and simulated load in tenths. It models wake, sleep, subscription and session startup. Tests exercise notifications arriving before and after write completion. The model uses no recorded packets.

By default, live entry requires date and time writes in the same connection. Without them the model acknowledges the write but sends no reply. Tests can opt into a hypothetical unsynchronized success. See [hardware observations](protocol.md#session-startup) for the limits of this model.

Use `python -m tests.ha_smoke` in a Home Assistant Core development environment to exercise entity creation, inspection, live timeout and clock-synced weight collection with virtual Bluetooth.

## Build the library

Run `uv build --wheel` to build `bodypedia_ble` in `dist/`. The wheel uses the protocol modules listed in [pyproject.toml](../pyproject.toml) from the same sources as the integration.

## Verify the Android app analysis

For a reproducible static check, generate a local object pool using [Blutter](https://github.com/worawit/blutter/tree/4a60ac648bf448c5a7596437243bcd0b9376fdf0) on the APK's ARM64 libraries (Dart 3.10.4). Run `uv run --no-project --with unicorn --with pyelftools python -m tools.verify_flutter PATH_TO_APK PATH_TO_PP_TXT`. Keep generated files outside the repository. The check matches ARM64 object loads, branch destinations, controller constants, method arguments and report field references in this particular build. It cannot validate runtime timing or server responses.

To compare Python with a bounded section of the native arithmetic, run `uv run --no-project --with unicorn --with pyelftools python -m tools.verify_native PATH_TO_APK`. The verifier pins the [manufacturer's bodypedia1110.apk](https://www.lightmove.tech/download/bodypedia1110.apk) to SHA-256 `f68e782606d03a9cc367233163d4f83af0fea1b100d9b0919b1f2adc1e297bf3`. It checks 19 intermediate values across 120 synthetic inputs. This checks arithmetic only. Field names, units, agreement with current app reports and accuracy on people remain unverified.
