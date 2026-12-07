import unittest
from unittest.mock import Mock
from scripts.collect_prices import collect, open_session, summarize


class PriceTests(unittest.TestCase):
    def test_grouped_sale_floor_area_and_page_boundary(self):
        row = {"articleNo": "a", "tradeTypeCode": "A1", "floorInfo": "2/20",
               "area2": "84.99", "dealOrWarrantPrc": "14억", "sameAddrMinPrc": "13억 500"}
        first = [row, dict(row, articleNo="b", sameAddrMinPrc="12억")]
        last = [row, dict(row, articleNo="c", sameAddrMinPrc="13억"),
                dict(row, articleNo="d", floorInfo="20/20"),
                dict(row, articleNo="e", floorInfo="1/20"),
                dict(row, articleNo="f", area2=85),
                dict(row, articleNo="g", tradeTypeCode="B1"),
                dict(row, articleNo="h", floorInfo="저/20")]
        def fetch(path, **query):
            self.assertEqual(query["sameAddressGroup"], "true")
            more = query["page"] == 1
            return dict(articleList=first if more else last, isMoreData=more)
        self.assertEqual(collect("123", fetch), dict(prices=[120000,130000,130500], count=3))
        self.assertEqual(summarize([]), dict(prices=[],count=0))

    def test_unexpected_response_fails(self):
        with self.assertRaises(KeyError):
            collect("123", lambda *a, **k: {"success": False})

    def test_session_uses_same_client_and_public_page_token(self):
        session = Mock(headers={})
        session.get.return_value.url = "https://new.land.naver.com/complexes"
        session.get.return_value.text = "eyJexample.payload.signature"
        open_session(session)
        self.assertEqual(session.headers["Authorization"], "Bearer eyJexample.payload.signature")
        session.get.return_value.url = "https://new.land.naver.com/404"
        with self.assertRaises(RuntimeError):
            open_session(session)

    def test_verified_type_handles_rounded_list_area(self):
        def fetch(path, **query):
            self.assertEqual(query["areaNos"], "11")
            row = dict(articleNo="1", areaName="107A", area2=85, tradeTypeCode="A1",
                       floorInfo="2/20", dealOrWarrantPrc="20억")
            return dict(isMoreData=False, articleList=[row, dict(row, articleNo="2", areaName="120B")])
        types = [dict(pyeongNo="11", pyeongName="107A", exclusiveArea="84.98")]
        self.assertEqual(collect("123", fetch, types), dict(prices=[200000], count=1))
