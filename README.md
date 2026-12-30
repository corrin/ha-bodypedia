# BodyPedia for Home Assistant

Read live and stable weight from a BodyPedia scale over local Bluetooth. No vendor account or cloud service is required.

**Experimental.** The Windows console captured a stable reading that matched the scale display. Direct measurement from Home Assistant and the weight units still need hardware verification. Body composition, history and battery level are unavailable in Home Assistant.

## Connect your scale

1. Copy [custom_components/bodypedia](https://github.com/corrin/ha-bodypedia/tree/main/custom_components/bodypedia) from the repository into your Home Assistant configuration directory under `custom_components/`. Restart Home Assistant.
2. Wake the scale within range of a Bluetooth adapter or proxy that supports connections. Close other scale apps and collectors.
3. In **Settings → Devices & services**, confirm the discovered scale. If discovery misses it, choose **Add integration → BodyPedia** and enter the [verified Bluetooth address](docs/console.md#identify-the-scale) while the scale is awake.
4. On the device page, press **Inspect Bluetooth services** to check the profile without sending scale commands.

## Take a reading

The startup sequence verified on Windows sets the scale's clock. To use it, enable **Set scale clock before measuring**. Each measurement attempt can then write Home Assistant's local date and time to the scale.

Wake the scale and press **Measure weight**. Watch **Session** and **Live weight**. The connection closes after a positive stable reading. Compare **Last stable weight** with the display before using it in automations.

**Measure on wake** starts a measurement on the next advertisement and after gaps longer than 30 seconds. Both switches reset to off when the integration reloads. Home Assistant can retain readings in its history.

## Guides

- [Test console and troubleshooting](docs/console.md) — identify a scale, record a session or investigate a stalled scan.
- [Bluetooth protocol](docs/protocol.md) — commands, packet layouts and hardware findings.
- [Body composition](docs/composition.md) — inspect offline data and understand the experimental estimate.
- [Development](docs/development.md) — run tests, build the Python library and verify app-derived behaviour.
