"""Local test console for one scale. No network listener or cloud client."""

import argparse
import asyncio
import json
import math
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

from bleak import BleakError

from custom_components.bodypedia.composition import bridge_fields, report
from custom_components.bodypedia.estimate import estimate
from custom_components.bodypedia.flutter import flutter_report
from custom_components.bodypedia.frames import is_reply
from custom_components.bodypedia.measurements import BodyScan

from . import capture

# Each preset is an independent experiment. No automatic escalation to writes.
MODES = {
    "1": ("Listen only", [], ""),
    "2": ("Handshake", ["--handshake"], ""),
    "3": ("Immediate live entry", ["--experiment"], ""),
    "4": ("Delayed live entry", ["--experiment", "--settle-ms", "500"], ""),
    "5": (
        "Sync clock and enter live mode",
        ["--experiment", "--sync-clock"],
        "Sets the clock on the scale.",
    ),
    "6": (
        "Android startup",
        ["--experiment", "--sync-clock", "--setup"],
        "Sets the clock and sends a setup command with unknown persistent effects.",
    ),
    "7": (
        "Body mode",
        ["--experiment", "--sync-clock", "--body"],
        "Sets the clock and requests bioimpedance after stable weight. Follow the scale manual.",
    ),
    "10": (
        "Body mode with progress feedback and estimated Flutter timing",
        [
            "--experiment",
            "--sync-clock",
            "--body",
            "--body-feedback",
            "--flutter-timing",
        ],
        "Sets the clock and requests bioimpedance with progress writes after a delay. Follow the scale manual.",
    ),
    "9": (
        "Body mode with progress feedback",
        ["--experiment", "--sync-clock", "--body", "--body-feedback"],
        "Sets the clock, requests bioimpedance and writes progress to the scale. Follow the scale manual.",
    ),
    "8": (
        "First offline record",
        ["--experiment", "--history-count", "1"],
        "Whether the scale consumes history on read is unknown.",
    ),
}


def sessions(folder):
    return sorted(
        [*folder.glob("scale-*.jsonl"), *(folder / "original").glob("scale-*.jsonl")],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )


def rows(path):
    with path.open(encoding="utf8") as stream:
        for line in stream:
            try:
                row = json.loads(line)
                if isinstance(row, dict) and "event" in row:
                    yield row
            except json.JSONDecodeError:
                yield {"event": "incomplete_line", "data": None}


def measurement_inputs(path):
    """Group adjacent decoded readings, with no carry-over across attempts or errors."""
    weight, scan, attempt = None, BodyScan(), None
    for row in rows(path):
        event, data = row["event"], row.get("data")
        if attempt != row.get("attempt") or event in {
            "start",
            "connected",
            "disconnected",
            "error",
            "incomplete_line",
            "invalid_frame",
            "stream_gap",
            "invalid_scan",
            "impedance_error",
            "history",
            "end",
        }:
            weight, scan, attempt = None, BodyScan(), row.get("attempt")
        if event == "impedance_pending" or (
            event == "command_attempt" and row.get("command") == "body"
        ):
            scan = BodyScan()
        if event == "history":
            groups = {int(k): v for k, v in data["segments"].items()}
            if data["weight"] > 0:
                yield {
                    "source": "history",
                    "local_time": data["local_time"],
                    **bridge_fields(data["weight"], groups),
                }
        elif event == "weight":
            stable = data["stable_weight"] > 0
            number = data["stable_weight"] if stable else data["weight"]
            if weight != number:
                scan = BodyScan()
            weight = number
            source = "stable" if stable else "current"
        elif event == "impedance" and weight and weight > 0:
            try:
                percent = scan.accept(data)
            except (KeyError, ValueError):
                scan = BodyScan()
                continue
            if percent == 100 and scan.completion_error() is None:
                yield {"source": source, **bridge_fields(weight, scan.bands)}
                weight, scan = None, BodyScan()


def estimates(path, *, height_cm, age, ohms_per_count, weight_unit):
    """Ignore display references and current-weight fallbacks."""
    if weight_unit not in ("kg", "lb"):
        raise ValueError("Confirm the SDK weight unit as kg or lb")
    factor = 1 if weight_unit == "kg" else 0.45359237
    for index, group in enumerate(measurement_inputs(path), 1):
        if group["source"] not in {"stable", "history"}:
            continue
        try:
            result = estimate(
                weight_kg=group["detail"]["p3"] / 10 * factor,
                height_cm=height_cm,
                age=age,
                resource=group["resource"],
                ohms_per_count=ohms_per_count,
            )
        except ValueError as error:
            result = {"rejected": str(error)}
        yield {"group": index, "weight_source": group["source"], **result}


def display_reference(path):
    ref_path = path.with_suffix(".reference.json")
    try:
        ref = json.loads(ref_path.read_text(encoding="utf8"))
    except FileNotFoundError:
        return {}
    except (ValueError, OSError):
        return {"invalid": True}
    if not isinstance(ref, dict) or ref.get("capture", path.name) != path.name:
        return {"invalid": True}
    if ref.get("value") is not None and ref.get("approximate_value") is not None:
        return {"invalid": True}
    for field in ("value", "approximate_value"):
        value = ref.get(field)
        if value is not None and (
            type(value) not in (int, float) or not 0 < value < math.inf
        ):
            return {"invalid": True}
    return ref


def summary(path):
    counts = Counter()
    scan_errors = Counter()
    peak = None
    first_stable_ns = body_delay_ms = None
    replies, commands = [], []
    stable = timeout = last = started = end_result = None
    config = {}
    multiple = formatted_reply = False
    for row in rows(path):
        last = row["event"]
        data = row.get("data")
        counts[last] += 1
        if last == "start":
            config = data
            started = row.get("time")
        elif last == "command_attempt":
            commands.append(row["command"])
            if (
                row["command"] == "body"
                and first_stable_ns is not None
                and "elapsed_ns" in row
            ):
                body_delay_ms = round((row["elapsed_ns"] - first_stable_ns) / 1_000_000)
        elif last == "session_reply":
            replies.append(data)
        elif last == "weight" and data["stable_weight"] > 0:
            if first_stable_ns is None:
                first_stable_ns = row.get("elapsed_ns")
            value = data["stable_weight"]
            multiple |= stable is not None and stable != value
            stable = value
        elif last == "stage_timeout":
            timeout = data
        elif last == "impedance_error":
            scan_errors[data["code"]] += 1
        elif last == "scan_progress":
            peak = max(peak or 0, data)
        elif last == "impedance_pending" or (
            last == "impedance"
            and data.get("frequency_khz") == 5
            and data.get("progress") == 0
        ):
            peak = peak or 0
        elif last == "end":
            end_result = data
        elif last == "notification" and counts["handshake_attempt"]:
            try:
                packet = bytes.fromhex(data)
            except (ValueError, TypeError):
                counts["invalid_notification"] += 1
            else:
                formatted_reply |= is_reply(packet, packet[1:5])

    ref = display_reference(path)
    outcome = "incomplete"
    if counts["finished"]:
        outcome = "ended"
    if last == "end":
        outcome = end_result
    if not counts["connected"] and not counts["services"] and counts["error"]:
        outcome = "no connection"
    if last in {"scan_start", "retry"}:
        outcome = "scan pending"
    if formatted_reply:
        outcome = "reply format OK"
    if "hello" in replies:
        outcome = "hello confirmed"
    if "live" in commands and "live" not in replies:
        outcome = "live unconfirmed"
    if "live" in replies:
        outcome = "live confirmed"
    if timeout:
        outcome = f"{timeout} timeout"
    if counts["weight"]:
        outcome = "weight frames"
    if stable:
        outcome = "stable value"
    if counts["history"]:
        outcome = "history received"
    if counts["scan_complete"]:
        outcome = "scan complete"
    elif scan_errors:
        outcome = f"scan error {next(iter(scan_errors))}"
    elif counts["scan_validation_error"]:
        outcome = "invalid scan"
    elif "body" in commands and stable:
        outcome = "scan incomplete"
    return {
        "file": path.name,
        "outcome": outcome,
        "delay_ms": config.get("settle_ms", 0),
        "body_delay_ms": body_delay_ms,
        "scan_errors": dict(scan_errors),
        "peak_percent": peak,
        "timeout": timeout,
        "commands": commands,
        "replies": replies,
        "counts": dict(counts),
        "started": started,
        "stable": stable,
        "invalid_reference": ref.get("invalid", False),
        "numeric_delta": (
            round(stable - ref["value"], 4)
            if stable is not None and not multiple and ref.get("value") is not None
            else None
        ),
        "reference": ref.get("value"),
        "approximate": ref.get("approximate_value"),
        "observation": ref.get("observation"),
        "unit": ref.get("unit"),
        "complete": bool(counts["end"] or counts["finished"]),
    }


def table(paths):
    print("\n  BODY PEDIA    /    PRIVATE CAPTURE LOG")
    print(
        "  #   Local start          Live    Body     RX   Peak   Result                 Stable    Display     Delta"
    )
    print("  " + "-" * 105)
    for index, path in enumerate(paths, 1):
        s = summary(path)
        dt = datetime.fromtimestamp(s["started"] or path.stat().st_mtime)
        display = "-" if s["reference"] is None else f"{s['reference']} {s['unit']}"
        if s["invalid_reference"]:
            display = "invalid"
        elif s["approximate"] is not None:
            display = f"~{s['approximate']} {s['unit']}"
        stable = s["stable"] if s["stable"] is not None else "-"
        body = "-" if s["body_delay_ms"] is None else f"{s['body_delay_ms']}ms"
        peak = "-" if s["peak_percent"] is None else f"{s['peak_percent']}%"
        delta = "-" if s["numeric_delta"] is None else f"{s['numeric_delta']:+g}"
        print(
            f"{index:3}   {dt:%Y-%m-%d %H:%M}   {s['delay_ms']:4}ms {body:>7} {s['counts'].get('notification', 0):5}   {peak:>4}   {s['outcome']:<21} {stable:>7}    {display:<10} {delta:>5}"
        )
    if not paths:
        print("  No captures yet.")


def reference(path, text, observation=""):
    text = text.strip().lower()
    match = re.fullmatch(r"~?\s*(\d+(?:\.\d+)?)\s*(kg|lb|st)", text)
    if not match:
        raise ValueError("Enter the display value followed by kg, lb or st")
    value, unit = float(match[1]), match[2]
    if not math.isfinite(value) or value <= 0 or unit not in ("kg", "lb", "st"):
        raise ValueError("Expected a positive displayed value and kg, lb or st")
    with path.with_suffix(".reference.json").open("x", encoding="utf8") as f:
        json.dump(
            {
                ("approximate_value" if text.startswith("~") else "value"): value,
                "observation": observation.strip(),
                "unit": unit,
                "source": "user_reported_display",
                "capture": path.name,
            },
            f,
        )


def observe(event, data, **fields):
    if event in {
        "advertisement",
        "services",
        "read_response",
        "start",
        "live_frame",
        "history_frame",
    }:
        return
    if event == "notification":
        data = f"{len(data) // 2} bytes"
    if event == "command_attempt":
        data = fields["command"]
    if event == "experiment_summary":
        data = f"{data} / {fields['readings']} weight frames"
    print(
        f"  {datetime.now():%H:%M:%S}  {event:25} {data if data is not None else ''}",
        flush=True,
    )


def run_test(key, address):
    title, options, warning = MODES[key]
    if not address:
        address = input("  Confirmed Bluetooth address > ").strip()
    if not re.fullmatch(r"(?:[a-fA-F0-9]{2}:){5}[a-fA-F0-9]{2}", address):
        raise ValueError("Expected a Bluetooth address")
    if warning and input(f"  {warning} Type YES to proceed > ") != "YES":
        return
    print(f"  {title}  /  Wake the scale once. Ctrl+C stops capture.")
    paths = []
    try:
        asyncio.run(
            capture.main(
                [address, "--scan-timeout", "90", "--attempts", "2", *options],
                on_open=paths.append,
                observer=observe,
            )
        )
    except (BleakError, OSError, KeyboardInterrupt) as exc:
        print("  Capture stopped", type(exc).__name__, str(exc))
    if paths:
        table(paths)
        if summary(paths[0])["counts"].get("connected"):
            text = input("  Displayed value and unit, or Enter to skip > ").strip()
            if text:
                reference(paths[0], text, input("  Display behaviour (optional) > "))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--address")
    parser.add_argument("--list", action="store_true")
    offline = parser.add_mutually_exclusive_group()
    offline.add_argument(
        "--estimate",
        type=Path,
        help="Experimental body fat estimate from a private JSONL capture",
    )
    parser.add_argument("--age", type=int)
    parser.add_argument("--height-cm", type=float)
    parser.add_argument("--ohms-per-count", type=float)
    parser.add_argument("--weight-unit", choices=("kg", "lb"))
    offline.add_argument(
        "--flutter-report",
        type=Path,
        help="Read a private Flutter detail JSON file offline",
    )
    offline.add_argument("--report", type=Path, help="Local SDK response JSON")
    offline.add_argument(
        "--inputs",
        type=Path,
        help="Inspect complete measurement groups from one JSONL capture",
    )
    args = parser.parse_args()
    inputs = {
        k: getattr(args, k)
        for k in ("height_cm", "age", "ohms_per_count", "weight_unit")
    }
    if args.estimate:
        if None in inputs.values():
            parser.error(
                "--estimate requires --age, --height-cm, --ohms-per-count and --weight-unit"
            )
        try:
            results = list(estimates(args.estimate, **inputs))
        except (OSError, ValueError, OverflowError, KeyError, TypeError) as error:
            parser.error(str(error))
        if not results:
            parser.error(
                "No complete scan with stable weight or history. No estimate produced."
            )
        print(json.dumps(results, indent=2, allow_nan=False))
        return
    if any(v is not None for v in inputs.values()):
        parser.error("Profile and unit arguments require --estimate")
    if args.flutter_report:
        try:
            print(
                json.dumps(
                    flutter_report(
                        json.loads(args.flutter_report.read_text(encoding="utf8"))
                    ),
                    indent=2,
                )
            )
        except (ValueError, OSError, OverflowError) as error:
            parser.error(str(error))
        return
    if args.inputs:
        print(json.dumps(list(measurement_inputs(args.inputs)), indent=2))
        return
    if args.report:
        print(
            json.dumps(
                report(**json.loads(args.report.read_text(encoding="utf8"))), indent=2
            )
        )
        return
    while True:
        paths = sessions(capture.ARCHIVE)
        table(paths)
        if args.list:
            return
        print()
        for key in sorted(MODES, key=int):
            name, _, warning = MODES[key]
            print(f"  {key}   {name}" + ("  [confirm]" if warning else ""))
        print("  D   Event detail    R   Add display reference    Q   Quit")
        try:
            choice = input("  Select > ").strip().upper()
            if choice == "Q":
                return
            if choice in MODES:
                run_test(choice, args.address)
            elif choice in {"R", "D"}:
                num = int(input("  Capture number > "))
                if not 1 <= num <= len(paths):
                    raise ValueError("Unknown capture")
                path = paths[num - 1]
                if choice == "D":
                    if note := summary(path)["observation"]:
                        print("Display observation", note)
                    for row in rows(path):
                        print(json.dumps(row))
                    input("  Enter to return ")
                else:
                    reference(
                        path,
                        input("  Display value and unit (~ for approximate) > "),
                        input("  Display behaviour (optional) > "),
                    )
        except (ValueError, OSError) as err:
            print("  ", err)
        except (EOFError, KeyboardInterrupt):
            return


if __name__ == "__main__":
    main()
