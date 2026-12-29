"""Flutter interpretations tested with arbitrary local numbers."""

import unittest

from custom_components.bodypedia.flutter import (
    METRICS,
    flutter_report,
    profile_arguments,
)


class FlutterTests(unittest.TestCase):
    def test_detail_model(self):
        model = {
            "data": {
                "a20": "24.7",
                "a55": 12,
                "a56": 28,
                "a68": 20,
                "p3": 60,
                "nickname": "private",
            },
            "analysis": {"j_12": {"val": 2}},
        }
        expected = flutter_report(model)
        self.assertEqual(expected, flutter_report({"code": 200, "data": model}))
        self.assertEqual(expected, flutter_report(model["data"]))
        self.assertEqual(
            expected["metrics"]["body_fat_percent"],
            {
                "value": 24.7,
                "field": "a20",
                "analysis_group": "j_12",
                "range": [12, 28],
            },
        )
        self.assertEqual(expected["metrics"]["skeletal_muscle"]["value"], 20)
        self.assertNotIn("private", str(expected))

    def test_all_metrics(self):
        source = {key: i for i, (key, *_) in enumerate(METRICS.values())}
        metrics = flutter_report(source)["metrics"]
        self.assertEqual(len(metrics), 12)
        self.assertEqual(metrics["weight"]["value"], 0)

    def test_incomplete(self):
        for example in (
            {"detail": {"p3": 400}, "resource": {}},
            {"p3": 1},
            {"code": 400, "data": {"a20": 1}},
            {"a20": True},
            {"a20": "inf"},
            {"a20": "nan"},
        ):
            with self.subTest(example=example), self.assertRaises(ValueError):
                flutter_report(example)

    def test_profile(self):
        for raw, expected in [(1, 1), ("1", 1), (2, 2), ("0", 2)]:
            self.assertEqual(
                profile_arguments(sex=raw, age=33, height="171.9"),
                {"sex": expected, "age": 33, "height": 171},
            )
