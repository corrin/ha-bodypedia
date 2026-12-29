"""Experimental interpretations of validated Android SDK messages."""

from dataclasses import asdict
from datetime import datetime
from struct import unpack_from

from .frames import parse_weight_fields, valid_frame

FREQUENCIES = {1: 5, 5: 50, 8: 250}
SEGMENTS = ("left_arm", "right_arm", "left_leg", "right_leg", "trunk")


class BodyScan:
    """Track the Android SDK's three five-step bands for a single measurement."""

    def __init__(self):
        self.bands = {}
        self.steps = {}

    def accept(self, data):
        freq = data["frequency_khz"]
        step = data["progress"]
        if freq not in FREQUENCIES.values() or not 0 <= step <= 5:
            raise ValueError("Unknown scan frequency or step")
        if freq == 5 and step == 0:
            return None
        previous = self.steps.get(freq)
        for higher in tuple(self.steps):
            if higher > freq:
                del self.steps[higher]
                del self.bands[higher]
        self.steps[freq] = step
        self.bands[freq] = data["segments"]
        if previous == step:
            return None
        offset = {5: 0, 50: 5, 250: 10}[freq]
        return int((step + offset) / 15 * 100)

    def completion_error(self):
        """Mirror BLEDevice.e at 100 percent. These codes are SDK-local."""
        previous = dict.fromkeys(SEGMENTS, 99999)
        for frequency in FREQUENCIES.values():
            band = self.bands.get(frequency)
            if band is None:
                return 2 if frequency == 250 else 1
            if any(previous[part] <= band[part] for part in SEGMENTS):
                return 1
            previous = band
        return None


def decode(frame):
    if not valid_frame(frame):
        raise ValueError("Invalid frame boundary or checksum")
    kind = frame[1]
    if len(frame) == 50 and kind == 8:
        timestamp = datetime(2000 + frame[2], *frame[3:8])
        fields = unpack_from(">i15H", frame, 8)
        return "history", {
            "local_time": timestamp.isoformat(),
            "weight": fields[0] / 10,
            "segments": {
                str(freq): dict(
                    zip(SEGMENTS, fields[1 + i * 5 : 6 + i * 5], strict=True)
                )
                for i, freq in enumerate(FREQUENCIES.values())
            },
        }
    if len(frame) != 30:
        raise ValueError("Unexpected frame size or history type")
    if kind in (1, 2):
        return "weight", asdict(parse_weight_fields(frame))
    if kind == 5:
        if frame[27] > 240:
            return "impedance_error", {"code": frame[27]}
        if frame[3] == 1 and frame[26] == 0:
            return "impedance_pending", {"progress": 0, "state": frame[27]}
        values = unpack_from(">4H8xH", frame, 8)
        return "impedance", {
            "data_type": frame[2],
            "frequency_code": frame[3],
            "frequency_khz": FREQUENCIES.get(frame[3]),
            "segments": dict(zip(SEGMENTS, values, strict=True)),
            "progress": frame[26],
            "state": frame[27],
        }
    if kind == 7:
        return "unit_report", {"raw": int.from_bytes(frame[6:8], "big")}
    return "unknown_frame", {"type": kind}
