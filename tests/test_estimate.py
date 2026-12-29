"""Independent arithmetic and scan quality checks for the local estimate."""

import json
import tempfile
import unittest
from pathlib import Path

from custom_components.bodypedia.composition import bridge_fields
from custom_components.bodypedia.estimate import estimate
from tools.console import estimates


def groups():
    return {
        freq: dict(
            zip(
                ("right_arm", "left_arm", "trunk", "right_leg", "left_leg"),
                [v + offset for v in (270, 270, 20, 220, 220)],
                strict=True,
            )
        )
        for freq, offset in ((5, 50), (50, 20), (250, 0))
    }


class EstimateTests(unittest.TestCase):
    def setUp(self):
        self.params = {
            "age": 42,
            "height_cm": 170,
            "ohms_per_count": 1,
            "weight_kg": 70,
            "resource": bridge_fields(70, groups())["resource"],
        }

    def test_synthetic(self):
        result = estimate(**self.params)
        self.assertEqual(result["resistance_sum_250_ohm"], 1000)
        self.assertEqual(result["estimated_resistance_sum_500_ohm"], 968.11)
        self.assertEqual(result["fat_free_mass_kg"], 50.2)
        self.assertEqual(result["fat_mass_kg"], 19.8)
        self.assertEqual(result["body_fat_percent"], 28.3)
        self.assertEqual(result["frequency_adjustment_percentage_points"], -2.18)
        self.assertFalse(result["validated_on_bodypedia"])

    def test_unit_conversion(self):
        self.params["resource"] = {
            k: v * 10 for k, v in self.params["resource"].items()
        }
        self.params["ohms_per_count"] = 0.1
        self.assertEqual(estimate(**self.params)["body_fat_percent"], 28.3)

    def test_reject_incomplete_invalid_and_impossible(self):
        for override in (
            {"age": 20},
            {"age": 83},
            {"height_cm": float("nan")},
            {"weight_kg": 40},
            {"ohms_per_count": 0.1},
            {"ohms_per_count": float("inf")},
            {"resource": {}},
            {"resource": self.params["resource"] | {"ra_5k_r": 270}},
            {"resource": self.params["resource"] | {"tr_250k_r": 0}},
        ):
            with self.subTest(override=override), self.assertRaises(ValueError):
                estimate(**(self.params | override))

    def test_capture(self):
        records = [{"event": "weight", "data": {"stable_weight": 70, "weight": 70}}]
        for f, segments in groups().items():
            records.append(
                {
                    "event": "impedance",
                    "data": {"frequency_khz": f, "progress": 5, "segments": segments},
                }
            )
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "scale-example.jsonl"

            def run():
                path.write_text("\n".join(map(json.dumps, records)), encoding="utf8")
                return list(
                    estimates(
                        path, height_cm=170, age=42, weight_unit="kg", ohms_per_count=1
                    )
                )

            self.assertEqual(run()[0]["body_fat_percent"], 28.3)
            records[0]["data"]["stable_weight"] = 0
            self.assertEqual(run(), [])
            records.append({"event": "impedance_error", "data": {"code": 245}})
            self.assertEqual(run(), [])
            records.append(
                {
                    "event": "history",
                    "data": {
                        "weight": 154.32,
                        "local_time": "example",
                        "segments": groups(),
                    },
                }
            )
            run()
            (result,) = estimates(
                path, height_cm=170, age=42, weight_unit="lb", ohms_per_count=1
            )
            self.assertEqual(result["body_fat_percent"], 28.3)
