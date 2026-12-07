import unittest
from scripts.collect_prices import summarize, summarize_articles, collect
from unittest.mock import patch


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

    def test_json_articles_all_floors(self):
        articles = [
            {"tradeTypeCode": "A1", "area2": 84.99, "dealOrWarrantPrc": "12억 5,000", "floorInfo": "1/23"},
            {"tradeTypeCode": "A1", "area2": 84, "dealOrWarrantPrc": "13억", "floorInfo": "23/23"},
            {"tradeTypeCode": "A1", "area2": 84.5, "dealOrWarrantPrc": "11억", "floorInfo": "중/23"},
            {"tradeTypeCode": "A1", "area2": 59, "dealOrWarrantPrc": "9억"},
            {"tradeTypeCode": "B1", "area2": 84, "dealOrWarrantPrc": "7억"},
        ]
        row = summarize_articles(articles)
        self.assertEqual(row["prices"], [110000, 125000, 130000])
        self.assertEqual(row["floors"], ["중층", "1층", "23층"])
        self.assertEqual(row["count"], 3)

    def test_json_pagination_and_repeated_id(self):
        a = {"articleNo": "1", "area2": 84, "realtorName": "not retained"}
        b = {"articleNo": "2", "area2": 84}
        with patch("scripts.collect_prices.get_json", side_effect=[
            {"articleList": [a], "isMoreData": True},
            {"articleList": [a, b], "isMoreData": False},
        ]) as request:
            self.assertEqual(collect("123"), [{"articleNo": "1", "area2": 84}, b])
            self.assertEqual(request.call_count, 2)
        with patch("scripts.collect_prices.get_json", return_value={"error": "denied"}):
            with self.assertRaises(RuntimeError):
                collect("123")
