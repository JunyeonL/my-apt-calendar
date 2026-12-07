import unittest
from scripts.collect_prices import summarize


class PriceTests(unittest.TestCase):
    def test_floor_area_price_and_trade(self):
        amount = "매매 13억 9,000 ~ 14억변동"
        area = "110D㎡ (전용84.99D)"
        rows = [[amount, area, "2/23층"], ["매매 12억", area, "3/23층"],
                ["매매 15억", area, "4/12층"], ["매매 12억", area, "7/12층"],
                [amount, area, "저/23층"], [amount, area, "1/23층"],
                [amount, area, "23/23층"], ["전세 6억", area, "6/23층"],
                [amount, "84A㎡ (전용59.96A)", "7/12층"]]
        self.assertEqual(summarize(rows), {"prices": [120000, 120000, 139000], "count": 7})

    def test_all_floors_including_unknown(self):
        area = "110A㎡ (전용84.99A)"
        rows = [["매매 10억", area, "1/23층"], ["매매 11억", area, "23/23층"],
                ["매매 12억", area, "고/23층"], ["매매 13억", area],
                ["매매 14억", area, "중/23층"], ["매매 15억", area, "저/23층"]]
        row = summarize(rows, details=True)
        self.assertEqual(row["prices"], [100000, 110000, 120000])
        self.assertEqual(row["floors"], ["1층", "23층", "고층"])
        self.assertEqual(row["count"], 6)
        self.assertEqual(row["unknown_floor_count"], 1)

    def test_no_eligible_and_failed_parse_are_distinct(self):
        self.assertEqual(summarize([]), {"prices": [], "count": 0})
        with self.assertRaises(ValueError):
            summarize([["매매 10억", "6/23층"]])
        with self.assertRaises(ValueError):
            summarize([["로딩중"]])
