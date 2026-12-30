import json
import tempfile
import unittest
from pathlib import Path

from custom_components.bodypedia.measurements import SEGMENTS
from tools.console import measurement_inputs, reference, sessions, summary


class ConsoleTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "scale-example.jsonl"
        self.path.touch()

    def event(self, name, data):
        with self.path.open("a", encoding="utf8") as out:
            print(json.dumps({"event": name, "data": data}), file=out)

    def test_display_is_independent(self):
        self.event("error", "timeout")
        original = self.path.read_bytes()
        reference(self.path, " 10.2kg ")
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(sessions(self.path.parent), [self.path])
        result = summary(self.path)
        self.assertEqual(result["reference"], 10.2)
        self.assertEqual(result["outcome"], "no connection")
        self.assertIsNone(result["stable"])
        self.assertIsNone(result["numeric_delta"])
        with self.assertRaises(FileExistsError):
            reference(self.path, "11 kg")

    def test_only_compare_one_distinct_stable_number(self):
        with self.assertRaises(ValueError):
            reference(self.path, "12")
        self.event("weight", {"stable_weight": 0})
        self.event("weight", {"stable_weight": 12.1})
        self.assertIsNone(summary(self.path)["numeric_delta"])
        reference(self.path, "12 kg")
        self.event("weight", {"stable_weight": 12.1})
        self.assertEqual(summary(self.path)["numeric_delta"], 0.1)
        self.event("weight", {"stable_weight": 12.2})
        self.assertIsNone(summary(self.path)["numeric_delta"])

    def band(self, freq, step=5):
        self.event(
            "impedance",
            {
                "frequency_khz": freq,
                "progress": step,
                "segments": {
                    name: {5: 250, 50: 50, 250: 5}[freq] + i
                    for i, name in enumerate(SEGMENTS)
                },
            },
        )

    def test_bridge_fields_and_order(self):
        self.event("weight", {"stable_weight": 12, "weight": 11})
        for freq in (50, 5, 250):
            self.band(freq)
        self.assertEqual(list(measurement_inputs(self.path)), [])
        for freq in (50, 50):
            self.band(freq)
        self.band(250, 1)
        self.assertEqual(list(measurement_inputs(self.path)), [])
        self.band(250)
        (group,) = measurement_inputs(self.path)
        self.assertEqual(group["source"], "stable")
        self.assertEqual(
            list(group["detail"].values()),
            [120, 251, 250, 254, 253, 252, 51, 50, 54, 53, 52, 6, 5, 9, 8, 7],
        )
        self.assertEqual(group["resource"]["ll_250k_r"], 7)
        self.assertEqual(len(group["resource"]), 15)

    def test_separate_measurements(self):
        self.event("weight", {"stable_weight": 0, "weight": 11})
        self.band(5)
        self.event("disconnected", None)
        self.event("weight", {"stable_weight": 0, "weight": 11})
        self.band(50)
        self.band(250)
        self.assertEqual(list(measurement_inputs(self.path)), [])
        self.band(5)
        self.band(50)
        self.band(250)
        (group,) = measurement_inputs(self.path)
        self.assertEqual(group["source"], "current")
        self.assertEqual(group["detail"]["p3"], 110)

    def test_history_input(self):
        groups = {str(f): dict.fromkeys(SEGMENTS, f) for f in [5, 50, 250]}
        self.event(
            "history", {"weight": 15, "local_time": "sample", "segments": groups}
        )
        (record,) = measurement_inputs(self.path)
        self.assertEqual(record["source"], "history")
        self.assertEqual(record["detail"]["p18"], 250)

    def test_scan_error_with_stable_weight_and_late_timeout(self):
        self.event("weight", {"stable_weight": 12})
        self.event("impedance_pending", {"progress": 0})
        self.event("impedance_error", {"code": 245})
        self.event("impedance_error", {"code": 245})
        self.event("stage_timeout", "keepalive")
        result = summary(self.path)
        self.assertEqual(result["outcome"], "scan error 245")
        self.assertEqual(result["scan_errors"], {245: 2})
        self.assertEqual(result["peak_percent"], 0)
        self.assertEqual(result["stable"], 12)
        self.assertEqual(result["timeout"], "keepalive")

    def test_timeout_phase(self):
        self.event("stage_timeout", "date")
        self.assertEqual(summary(self.path)["outcome"], "date timeout")

    def test_approximate_is_excluded_from_delta(self):
        self.event("weight", {"stable_weight": 10.1})
        reference(self.path, "~10 kg", "flashing")
        result = summary(self.path)
        self.assertEqual(result["approximate"], 10)
        self.assertEqual(result["observation"], "flashing")
        self.assertIsNone(result["numeric_delta"])

    def test_damaged_reference_preserves_capture_summary(self):
        self.event("weight", {"stable_weight": 12})
        self.event("end", "complete")
        for ref in (
            "{",
            "[]",
            '{"value":"abc"}',
            '{"value":12,"approximate_value":11}',
        ):
            self.path.with_suffix(".reference.json").write_text(ref, encoding="utf8")
            result = summary(self.path)
            self.assertTrue(result["invalid_reference"])
            self.assertIsNone(result["numeric_delta"])
            self.assertEqual(result["stable"], 12)
            self.assertTrue(result["complete"])

    def test_gap_separates_scans(self):
        self.event("weight", {"stable_weight": 15, "weight": 15})
        self.band(5)
        self.event("stream_gap", 3)
        self.band(50)
        self.band(250)
        self.assertEqual(list(measurement_inputs(self.path)), [])

    def test_damaged_handshake(self):
        self.event("handshake_attempt", "test")
        self.event("notification", "not hex")
        result = summary(self.path)
        self.assertEqual(result["counts"]["invalid_notification"], 1)
        self.assertEqual(result["outcome"], "incomplete")

    def test_interrupted(self):
        self.path.write_text('{"event":', encoding="utf8")
        self.assertFalse(summary(self.path)["complete"])
