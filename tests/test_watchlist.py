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

    def run_refresh(self, dates, slot=None):
        self.calls = []
        argv = ["refresh_watchlist.py"]
        if slot:
            argv += ["--manual"] if slot == "manual" else ["--recover-previous"] if slot == "recovery" else ["--slot", slot]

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
             patch("sys.argv", argv), redirect_stdout(io.StringIO()):
            collector.main()

    def test_recover_yesterday_only_once_without_claiming_today(self):
        day = (dt.date.fromisoformat(self.today) - dt.timedelta(days=1)).isoformat()
        with self.assertRaisesRegex(SystemExit, "0/2"):
            self.run_refresh({"a": day, "b": day}, "13")
        data = json.loads(self.path.read_text())
        self.assertNotIn(self.today, data["history"])
        self.assertTrue(data["last_success_at"].startswith("2020"))
        row = data["history"][day]["수지구청역"]["A"]
        self.assertNotIn("refresh_slot", row)
        self.assertEqual(row["as_of"], day)
        row["prices"] = [85000]
        self.path.write_text(json.dumps(data))
        with self.assertRaises(SystemExit):
            self.run_refresh({"a": day, "b": day}, "13")
        self.assertEqual(json.loads(self.path.read_text()), data)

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

    def test_both_rounds_and_partial_evening_retry(self):
        dates = {"a": self.today, "b": self.today}
        self.run_refresh(dates, "09")
        self.assertEqual(self.calls, ["a", "b"])
        morning = json.loads(self.path.read_text())
        self.assertEqual(morning["status"]["refresh_slot"], "09")
        self.run_refresh({}, "09")
        self.assertEqual(self.calls, [])
        with self.assertRaisesRegex(SystemExit, "1/2"):
            self.run_refresh({"a": self.today, "b": "2020-01-01"}, "17")
        self.assertEqual(self.calls, ["a", "b"])
        partial = json.loads(self.path.read_text())
        self.assertEqual(partial["status"]["success"], 1)
        self.assertEqual(partial["last_success_at"], morning["last_success_at"])
        self.assertEqual(partial["history"][self.today]["가락동"]["B"]["refresh_slot"], "09")
        self.run_refresh({"b": self.today}, "17")
        self.assertEqual(self.calls, ["b"])
        evening = json.loads(self.path.read_text())
        self.assertEqual(evening["status"]["refresh_slot"], "17")
        self.assertEqual(evening["status"]["success"], 2)
        self.assertEqual(evening["history"][self.today]["가락동"]["B"]["refresh_slot"], "17")
        self.run_refresh({}, "17")
        self.assertEqual(self.calls, [])
        self.run_refresh({}, "09")
        self.assertEqual(self.calls, [])
        self.assertEqual(json.loads(self.path.read_text()), evening)

    def test_afternoon_refresh_and_later_evening(self):
        dates = {"a": self.today, "b": self.today}
        for slot in ("09", "13", "17"):
            self.run_refresh(dates, slot)
            self.assertEqual(self.calls, ["a", "b"])
            result = json.loads(self.path.read_text())
            self.assertEqual(result["status"]["refresh_slot"], slot)
            self.assertEqual(result["history"][self.today]["가락동"]["B"]["refresh_slot"], slot)
            self.run_refresh({}, slot)
            self.assertEqual(self.calls, [])
            self.run_refresh({}, "09")
            self.assertEqual(self.calls, [])
        self.run_refresh({}, "13")
        self.assertEqual(self.calls, [])

    def test_manual_rechecks_every_row_and_does_not_count_stale_replies(self):
        self.run_refresh({"a": self.today, "b": self.today}, "manual")
        self.assertEqual(self.calls, ["a", "b"])
        full = json.loads(self.path.read_text())
        self.assertEqual(full["status"]["success"], 2)
        self.assertIn(full["status"]["refresh_slot"], ("09", "13", "17"))
        with self.assertRaisesRegex(SystemExit, "1/2"):
            self.run_refresh({"a": "2020-01-01", "b": self.today}, "manual")
        self.assertEqual(self.calls, ["a", "b"])
        partial = json.loads(self.path.read_text())
        self.assertEqual(partial["history"][self.today]["수지구청역"], full["history"][self.today]["수지구청역"])
        self.assertEqual(partial["last_success_at"], full["last_success_at"])
        self.assertEqual(partial["status"]["success"], 1)


    def test_overnight_recovery_only_missing_and_no_false_slot(self):
        day=(dt.date.fromisoformat(self.today)-dt.timedelta(days=1)).isoformat()
        with self.assertRaisesRegex(SystemExit,"1/2"):
            self.run_refresh({"a":day,"b":"2020-01-01"},"recovery")
        partial=json.loads(self.path.read_text())
        self.assertNotIn(self.today,partial["history"])
        self.assertNotIn("refresh_slot",partial["history"][day]["수지구청역"]["A"])
        self.assertEqual(partial["last_backfill"]["success"],1)
        self.run_refresh({"b":day},"recovery")
        self.assertEqual(self.calls,["b"])
        full=json.loads(self.path.read_text())
        self.assertEqual(full["last_backfill"]["success"],2)
        self.assertTrue(full["last_success_at"].startswith("2020"))
        self.assertNotIn("status",full)
        self.run_refresh({},"recovery")
        self.assertEqual(self.calls,[])
        self.assertEqual(json.loads(self.path.read_text()),full)

    def test_overnight_recovery_does_not_relabel_new_day(self):
        original=self.path.read_bytes()
        with self.assertRaisesRegex(SystemExit,"0/2"):
            self.run_refresh({"a":self.today,"b":self.today},"recovery")
        self.assertEqual(self.path.read_bytes(),original)

    def test_each_area_group_requires_valid_date_and_count(self):
        group={"pyeong":34,"private_area_m2":"84.9","sale_listings":{
            "count":1,"asking_min_manwon":90000,"asking_max_manwon":97000,"as_of":self.today}}
        empty={"pyeong":35,"private_area_m2":"84.8","sale_listings":{"count":0}}
        with self.assertRaisesRegex(ValueError,"Missing source date"):
            collector.summarize({"pyeongs":[group,empty]},"a","A")
        empty["sale_listings"]["as_of"]=self.today
        empty["sale_listings"]["count"]=-1
        with self.assertRaisesRegex(ValueError,"Invalid listing count"):
            collector.summarize({"pyeongs":[group,empty]},"a","A")
