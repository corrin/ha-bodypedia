import json
import tempfile
import unittest
from pathlib import Path

from tools.console import reference, sessions, summary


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

    def test_interrupted(self):
        self.path.write_text('{"event":', encoding="utf8")
        self.assertFalse(summary(self.path)["complete"])
