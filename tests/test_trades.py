import datetime as dt
import unittest
import json
import tempfile
from pathlib import Path
from unittest.mock import patch
from scripts import fetch_trades as collector
from scripts.fetch_trades import months_for,area_ok,aggregate,group_matches,trade_stats,annotate_trade
class TradeTests(unittest.TestCase):
    def test_completed_month_window(self):
        self.assertEqual(months_for(dt.date(2026,12,7)),["202606","202607","202608","202609","202610","202611"])
        self.assertEqual(months_for(dt.date(2027,1,1)),["202607","202608","202609","202610","202611","202612"])
    def test_actual_extrema_exclude_cancelled_and_wrong_area(self):
        cfg={"테스트":("가락동",["테스트"])}
        row=lambda p,a="84.9",cancel="",dong="가락동":dict(aptNm="테스트",umdNm=dong,dealAmount=str(p),excluUseAr=a,cdealDay=cancel)
        self.assertEqual(aggregate([row(120000),row(130000),row(100000,"59.9"),row(90000,cancel="26.12.01"),row(80000,dong="문정동")],cfg)["테스트"],{"min":120000,"max":130000,"max_date":None,"count":2,"complete":True})
    def test_near_84_exceptions(self):
        self.assertTrue(group_matches("가락금호","84.85~85"))
        self.assertTrue(area_ok("가락미륭",83.58))
        self.assertFalse(area_ok("헬리오시티",83.58))

    def test_highest_transaction_contract_date(self):
        result=trade_stats([(130000,"2026-06-15"),(150000,"2026-08-01"),(150000,"2026-11-20"),(140000,"2026-11-30")])
        self.assertEqual(result["max"],150000)
        self.assertEqual(result["max_date"],"2026-11-20")
        partial=trade_stats([(150000,"2026-11-20"),(140000,"2026-10-01")],False)
        self.assertEqual(partial["max"],150000)
        self.assertEqual(partial["max_date"],"2026-11-20")
        self.assertFalse(partial["complete"])

    def test_new_high_only_on_verified_increase(self):
        today=dt.date(2026,12,11)
        old={"max":100,"complete":True}
        row={"max":110,"complete":True}
        self.assertNotIn("new_high_on",annotate_trade(row,{},today))
        marked=annotate_trade(row,old,today)
        self.assertEqual(marked["new_high_on"],"2026-12-11")
        self.assertEqual(annotate_trade(row,marked,dt.date(2026,12,12))["new_high_on"],"2026-12-11")
        self.assertNotIn("new_high_on",annotate_trade({"max":90,"complete":True},old,today))
        self.assertNotIn("new_high_on",annotate_trade({"max":120,"complete":False},old,today))

    def test_recent_returned_has_no_contract_date_cutoff(self):
        today=dt.date(2026,12,11)
        name="반포자이"
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            (root/"prices").mkdir()
            (root/"prices/watchlist-summary.json").write_text(json.dumps({"regions":{"반포동":{"complexes":[[name,""]]}},"history":{"2026-12-11":{"반포동":{name:{"url":"https://m.richgo.ai/realty/danji/a"}}}}}))
            def fetch(method,args):
                if method=="get_apartment_overview":
                    return {"danji_id":"a","pyeongs":[{"pyeong":34,"private_area_m2":"84.9"}]}
                return {"danji_id":"a","pyeong":34,"trades":[{"contract_date":"2025-01-01","private_area_m2":84.9,"price_manwon":150000},{"contract_date":"2026-12-10","private_area_m2":84.9,"price_manwon":160000},{"contract_date":"2026-12-10","private_area_m2":59.9,"price_manwon":200000}]}
            with patch.multiple(collector,ROOT=root,mcp=fetch):
                report=collector.richgo_report(today)
            row=report["regions"]["반포동"][name]
            self.assertEqual(row["count"],2)
            self.assertEqual(row["max"],160000)
            self.assertEqual(row["min"],150000)
            self.assertEqual(report["scope"],"recent_returned")
