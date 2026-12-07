import datetime as dt
import unittest
from scripts.fetch_trades import months_for,area_ok,aggregate,group_matches
class TradeTests(unittest.TestCase):
    def test_completed_month_window(self):
        self.assertEqual(months_for(dt.date(2026,12,7)),["202606","202607","202608","202609","202610","202611"])
        self.assertEqual(months_for(dt.date(2027,1,1)),["202607","202608","202609","202610","202611","202612"])
    def test_actual_extrema_exclude_cancelled_and_wrong_area(self):
        cfg={"테스트":("가락동",["테스트"])}
        row=lambda p,a="84.9",cancel="",dong="가락동":dict(aptNm="테스트",umdNm=dong,dealAmount=str(p),excluUseAr=a,cdealDay=cancel)
        self.assertEqual(aggregate([row(120000),row(130000),row(100000,"59.9"),row(90000,cancel="26.12.01"),row(80000,dong="문정동")],cfg)["테스트"],{"min":120000,"max":130000,"count":2})
    def test_near_84_exceptions(self):
        self.assertTrue(group_matches("가락금호","84.85~85"))
        self.assertTrue(area_ok("가락미륭",83.58))
        self.assertFalse(area_ok("헬리오시티",83.58))
