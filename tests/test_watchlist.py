import datetime as dt
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from scripts import refresh_watchlist as collector


class DailyQuotes(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "summary.json"
        self.today = dt.datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat()
        self.path.write_text(json.dumps({
            "regions": {"수지구청역": {"complexes": [["A", ""]]}, "영통구": {"complexes": []},
                        "가락동": {"complexes": [["B", ""]]}},
            "richgo_ids": {"수지구청역/A": "a", "가락동/B": "b"},
            "last_success_at": "2020-01-01T09:00:00+09:00",
            "history": {"2020-01-01": {"수지구청역": {"A": {"as_of": "2020-01-01"}}}}
        }))
        self.summary = self.path.with_suffix(".md")

    def run_refresh(self, dates):
        self.calls = []

        def fetch(method, params):
            key = params["danji_id"]
            self.calls.append(key)
            if key not in dates:
                raise RuntimeError("Unexpected call")
            return {"danji_id": key, "household_count": 100,
                    "pyeongs": [{"pyeong": 34, "private_area_m2": "84.9", "sale_listings": {
                        "count": 2, "asking_min_manwon": 90000, "asking_max_manwon": 97000,
                        "as_of": dates[key]}}]}

        with patch.multiple(collector, PATH=self.path, TRADES=self.path.with_suffix(".none"), mcp=fetch), \
             patch.dict(os.environ, GITHUB_STEP_SUMMARY=str(self.summary)), \
             patch("sys.argv", ["refresh_watchlist.py"]), redirect_stdout(io.StringIO()):
            collector.main()

    def test_stale_source_is_a_failure_and_keeps_history(self):
        original = self.path.read_bytes()
        with self.assertRaisesRegex(SystemExit, "0/2"):
            self.run_refresh({"a": "2020-01-01", "b": "2020-01-01"})
        self.assertEqual(original, self.path.read_bytes())
        self.assertIn("0/2", self.summary.read_text())

    def test_partial_saved_retry_only_missing_then_skip_complete(self):
        with self.assertRaisesRegex(SystemExit, "1/2"):
            self.run_refresh({"a": self.today, "b": "2020-01-01"})
        partial = json.loads(self.path.read_text())
        self.assertEqual(partial["status"]["success"], 1)
        self.assertTrue(partial["last_success_at"].startswith("2020"))
        self.run_refresh({"b": self.today})
        self.assertEqual(self.calls, ["b"])
        complete = json.loads(self.path.read_text())
        self.assertEqual(complete["status"]["success"], 2)
        self.assertTrue(complete["last_success_at"].startswith(self.today))
        self.run_refresh({})
        self.assertEqual(self.calls, [])
        self.assertEqual(json.loads(self.path.read_text()), complete)
