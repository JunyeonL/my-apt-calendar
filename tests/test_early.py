import json
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'scripts'))
from applyhome_early import parse_notice


class EarlyNotices(unittest.TestCase):
    def page(self):
        article = {'@type': 'Article', 'about': {'name': '일정 검증용 단지', 'address': {
            'addressRegion': '경기', 'streetAddress': '경기도 테스트시'}}}
        return ('<script type="application/ld+json">' + json.dumps([article]) + '</script>'
                '<a href="https://www.applyhome.co.kr/ai/aia/selectAPTLttotPblancDetail.do?houseManageNo=2026000999&amp;pblancNo=2026000999">원문</a>'
                '<ol class="timeline"><li><b>입주자모집공고</b><time>2026년 12월 11일</time></li>'
                '<li><b>일반공급 1순위</b><time>2026년 12월 22일 해당지역 · 2026년 12월 23일 기타지역</time></li></ol>')

    def test_official_identifiers_and_area_dates(self):
        item = parse_notice(self.page(), '2026000999')
        self.assertEqual(item['id'], 'apt-2026000999-2026000999')
        self.assertEqual(item['dates']['GNRL_RNK1_CRSPAREA_RCPTDE'], '2026-12-22')
        self.assertEqual(item['dates']['GNRL_RNK1_ETC_AREA_RCPTDE'], '2026-12-23')
        self.assertIsNone(item['households'])

    def test_mismatched_official_id_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_notice(self.page(), '2026000998')

    def test_ambiguous_dates_are_rejected(self):
        with self.assertRaises(ValueError):
            parse_notice(self.page().replace('해당지역', '').replace('기타지역', ''), '2026000999')
