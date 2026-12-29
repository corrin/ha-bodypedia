"""Recording guarantees for local Bluetooth investigations."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tools.capture import Recorder


class RecordingTests(TestCase):
    def test_visible_before_close_and_ordered_across_attempts(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "session.jsonl"
            with path.open("x", encoding="utf8") as stream:
                log = Recorder(stream)
                log("scan_start", attempt=1)
                log("error", "timeout", attempt=1, error_type="TimeoutError")
                log("scan_start", attempt=2)
                rows = [json.loads(line) for line in path.read_text().splitlines()]
                self.assertEqual([row["seq"] for row in rows], [1, 2, 3])
                self.assertEqual([row["attempt"] for row in rows], [1, 1, 2])
                self.assertEqual(rows[1]["error_type"], "TimeoutError")
                self.assertLessEqual(rows[0]["elapsed_ns"], rows[-1]["elapsed_ns"])
