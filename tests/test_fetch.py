import importlib.util
import pathlib
import json
import os
import tempfile
import unittest
from unittest import mock

file=pathlib.Path(__file__).resolve().parents[1]/'scripts'/'fetch_applyhome.py'
spec=importlib.util.spec_from_file_location('fetch_applyhome',file)
mod=importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

class FetchTests(unittest.TestCase):
    def test_two_month_window_rolls_at_korean_month_boundaries(self):
        self.assertEqual(mod.collection_window(mod.dt.date(2026, 12, 31)), ('2026-12-01', '2027-01-31'))
        self.assertEqual(mod.collection_window(mod.dt.date(2028, 1, 1)), ('2028-01-01', '2028-02-29'))

    def test_receipts_crossing_months_are_kept_but_winner_dates_do_not_extend_retention(self):
        window = ('2026-11-01', '2026-12-31')
        dates = {'GNRL_RNK1_ETC_AREA_RCPTDE': '2026-10-30', 'GNRL_RNK1_ETC_AREA_ENDDE': '2026-11-02'}
        self.assertTrue(mod.in_window(dates, '2026-06-01', *window))
        self.assertFalse(mod.in_window({'RCEPT_BGNDE':'2026-10-02', 'PRZWNER_PRESNATN_DE':'2026-11-03'}, '2026-09-01', *window))
        self.assertTrue(mod.in_window({}, '2026-12-31', *window))
        self.assertFalse(mod.in_window({'RCEPT_BGNDE':'2027-01-01'}, '2026-12-01', *window))

    def test_empty_window_expires_stale_data_without_fetching_models(self):
        old = {'HOUSE_MANAGE_NO': 1, 'PBLANC_NO': 2, 'RCRIT_PBLANC_DE': '2020-01-01'}
        with tempfile.TemporaryDirectory() as folder:
            dest = pathlib.Path(folder) / 'listings.json'
            dest.write_bytes(b'old data')
            with mock.patch.object(mod, 'DEST', dest), mock.patch.dict(os.environ, {'DATA_GO_KR_API_KEY':'dummy'}), mock.patch.object(mod, 'fetch_all', side_effect=[[old]] + [[]] * (len(mod.ENDPOINTS) - 1)) as fetch:
                self.assertEqual(mod.main(), 0)
            self.assertEqual(fetch.call_count, len(mod.ENDPOINTS))
            self.assertEqual(json.loads(dest.read_text())['items'], [])

    def test_zero_or_partial_feed_preserves_in_window_notices_and_new_data(self):
        def item(n, category='apt', day='2026-12-22'):
            return {'id': f'{category}-2026000{n}-2026000{n}', 'category': category,
                    'name': f'notice {n}', 'announcementDate': day,
                    'dates': {'RCEPT_BGNDE': day}, 'models': [{'type': '084'}]}
        previous = {'updatedAt': '2026-12-21T02:30:51+00:00',
                    'items': [item(n) for n in range(1, 6)] +
                             [item(7, 'remaining'), item(8, day='2026-11-20')]}
        payload = {'window': {'first': '2026-12-01', 'last': '2027-01-31'},
                   'updatedAt': '2026-12-22T03:50:53+00:00',
                   'sourceInfo': {'aptAt': '2026-12-22T03:50:53+00:00'},
                   'items': [item(1), item(9), item(7, 'remaining')]}
        partial = json.loads(json.dumps(payload))
        mod.retain_on_degraded_feed(partial, previous, set())
        self.assertEqual(partial['sourceInfo']['retainedPrevious'], 4)
        mod.retain_on_degraded_feed(payload, previous, {'apt'})
        self.assertEqual(len(payload['items']), 7)
        self.assertEqual(payload['sourceInfo']['retainedPrevious'], 4)
        self.assertEqual(payload['sourceInfo']['aptAt'], previous['updatedAt'])
        self.assertNotIn(item(8, day='2026-11-20'), payload['items'])
        self.assertIn(item(9), payload['items'])
        self.assertEqual(len({i['id'] for i in payload['items']}), 7)

    def test_normal_small_change_does_not_restore_removed_notice(self):
        old = {'id': 'apt-1-1', 'category': 'apt', 'name': 'old',
               'announcementDate': '2026-12-22', 'dates': {}}
        new = dict(old, id='apt-2-2', name='new')
        payload = {'window': {'first': '2026-12-01', 'last': '2027-01-31'}, 'items': [new]}
        mod.retain_on_degraded_feed(payload, {'items': [old, new]}, set())
        self.assertEqual(payload['items'], [new])

    def test_supply_breakdown_and_second_rank_dates(self):
        row={'HOUSE_MANAGE_NO':42,'PBLANC_NO':49,'HOUSE_NM':'테스트',
             'SPECLT_RDN_EARTH_AT':'Y','PUBLIC_HOUSE_EARTH_AT':'Y',
             'GNRL_RNK2_ETC_AREA_RCPTDE':'2026-11-24','GNRL_RNK2_ETC_AREA_ENDDE':'2026-11-25'}
        models={('42','49'):[{'HOUSE_TY':'084.9409A','SUPLY_HSHLDCO':'51','SPSPLY_HSHLDCO':'59',
                              'MNYCH_HSHLDCO':'10','NWBB_HSHLDCO':'0','NWWDS_HSHLDCO':'20','LTTOT_TOP_AMOUNT':'182700'}]}
        result=mod.normalize(row,'apt',models)
        model=result['models'][0]
        self.assertEqual(model['supply'],51)
        self.assertEqual(model['specialSupply'],59)
        self.assertEqual(model['totalSupply'],110)
        self.assertEqual(model['specialBreakdown']['multiChild'],10)
        self.assertEqual(model['specialBreakdown']['newborn'],0)
        self.assertIsNone(model['specialBreakdown']['elderlyParent'])
        self.assertEqual(result['dates']['GNRL_RNK2_ETC_AREA_ENDDE'],'2026-11-25')
        self.assertTrue(result['speculative'])
        self.assertTrue(result['publicDistrict'])

    def test_unknown_supply_count_is_not_invented_as_zero(self):
        row={'HOUSE_MANAGE_NO':42,'PBLANC_NO':49}
        result=mod.normalize(row,'remaining',{('42','49'):[{'HOUSE_TY':'084','SUPLY_HSHLDCO':'3'}]})
        self.assertIsNone(result['models'][0]['specialSupply'])
        self.assertIsNone(result['models'][0]['totalSupply'])

    def test_apt_area_comes_from_model_type_not_supply_area(self):
        self.assertEqual(mod.exclusive_area({'HOUSE_TY': '084.9409A', 'SUPLY_AR': '112.3'}), 84.9409)
        self.assertEqual(mod.exclusive_area({'HOUSE_TY': '059.9900', 'EXCLUSE_AR': '59.99'}), 59.99)
        self.assertIsNone(mod.exclusive_area({'HOUSE_TY': '미정', 'SUPLY_AR': '112.3'}))
        self.assertIsNone(mod.exclusive_area({'HOUSE_TY': '000.0000'}))

    def test_filtered_pagination_uses_match_count(self):
        response = {'data': [{'HOUSE_MANAGE_NO': 1}], 'totalCount': 9999, 'matchCount': 1}
        with mock.patch.object(mod, 'query', return_value=response) as query:
            result = mod.fetch_all('detail', 'test-key', {'cond[RCRIT_PBLANC_DE::GTE]': '2026-01-01'})
        self.assertEqual(len(result), 1)
        query.assert_called_once_with('detail', 'test-key', 1, {'cond[RCRIT_PBLANC_DE::GTE]': '2026-01-01'})

    def test_truncated_pagination_fails(self):
        responses = [{'data': [{'id': 1}], 'matchCount': 2}, {'data': [], 'matchCount': 2}]
        with mock.patch.object(mod, 'query', side_effect=responses):
            with self.assertRaisesRegex(RuntimeError, 'incomplete response'):
                mod.fetch_all('detail', 'test-key')

    def test_api_errors_do_not_expose_request_key(self):
        secret = 'dummy-secret-only-for-test'
        error = mod.urllib.error.URLError('https://api.example/?serviceKey=' + secret)
        with mock.patch.object(mod.urllib.request, 'urlopen', side_effect=error), mock.patch.object(mod.time, 'sleep'):
            with self.assertRaises(RuntimeError) as raised:
                mod.query('detail', secret, 1)
        self.assertNotIn(secret, str(raised.exception))

    def test_missing_key_preserves_dataset(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = pathlib.Path(folder) / 'listings.json'
            dest.write_bytes(b'previous dataset')
            with mock.patch.object(mod, 'DEST', dest), mock.patch.dict(os.environ, {'DATA_GO_KR_API_KEY': ''}):
                self.assertEqual(mod.main(), 2)
            self.assertEqual(dest.read_bytes(), b'previous dataset')

    def test_partial_fetch_failure_preserves_dataset(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = pathlib.Path(folder) / 'listings.json'
            dest.write_bytes(b'previous dataset')
            with mock.patch.object(mod, 'DEST', dest), mock.patch.dict(os.environ, {'DATA_GO_KR_API_KEY': 'dummy'}), mock.patch.object(mod, 'fetch_all', side_effect=[[], RuntimeError('API unavailable')]):
                with self.assertRaises(RuntimeError):
                    mod.main()
            self.assertEqual(dest.read_bytes(), b'previous dataset')

    def test_collection_decodes_key_and_publishes_only_public_fields(self):
        today = mod.dt.datetime.now(mod.ZoneInfo('Asia/Seoul')).date().isoformat()
        row = {'HOUSE_MANAGE_NO': 42, 'PBLANC_NO': 49, 'HOUSE_NM': '테스트 공고', 'RCRIT_PBLANC_DE': today, 'serviceKey': 'private'}
        with tempfile.TemporaryDirectory() as folder:
            dest = pathlib.Path(folder) / 'data' / 'listings.json'
            with mock.patch.object(mod, 'DEST', dest), mock.patch.dict(os.environ, {'DATA_GO_KR_API_KEY': 'dummy%2Bkey%3D'}), mock.patch.object(mod, 'fetch_all', side_effect=[[row]] + [[]] * len(mod.ENDPOINTS)) as fetch:
                self.assertEqual(mod.main(), 0)
            self.assertEqual(fetch.call_args_list[0].args[1], 'dummy+key=')
            self.assertIn('cond[RCRIT_PBLANC_DE::LTE]', fetch.call_args_list[0].args[2])
            self.assertEqual(fetch.call_args_list[1].args[2], {'cond[HOUSE_MANAGE_NO::EQ]':'42', 'cond[PBLANC_NO::EQ]':'49'})
            payload = json.loads(dest.read_text())
            self.assertEqual(len(payload['items']), 1)
            self.assertNotIn('serviceKey', dest.read_text())
            self.assertNotIn('dummy', dest.read_text())
            self.assertFalse(dest.with_suffix('.json.tmp').exists())

    def test_supply_families_and_model_semantics(self):
        self.assertEqual(len(mod.ENDPOINTS), 5)
        self.assertEqual(mod.supply_type({'HOUSE_SECD':'06'}, 'remaining'), '불법행위재공급')
        self.assertEqual(mod.supply_type({}, 'optional'), '임의공급')
        self.assertEqual(mod.supply_type({'HOUSE_DTL_SECD':'02'}, 'urban'), '오피스텔')
        m = mod.normalize_model({'GP':'5','TP':'84B','EXCLUSE_AR':'84.3','SUPLY_AMOUNT':'95,000',
                                 'SUBSCRPT_REQST_AMOUNT':'300','SUPLY_HSHLDCO':'10'}, 'urban')
        self.assertEqual((m['type'], m['priceManwon'], m['totalSupply'], m['supply']), ('5군 · 84B', 95000, 10, None))
        m = mod.normalize_model({'SUPLY_HSHLDCO':10,'GNSPLY_HSHLDCO':6,'SPSPLY_AGED_HSHLDCO':1}, 'publicRent')
        self.assertEqual((m['supply'], m['specialSupply'], m['specialBreakdown']['elderly']), (6, 4, 1))

    def test_date(self):
        self.assertEqual(mod.date('20261119'),'2026-11-19')
        self.assertIsNone(mod.date('not a date'))

    def test_normalization(self):
        row={'HOUSE_MANAGE_NO':42,'PBLANC_NO':49,'HOUSE_NM':'테스트 단지',
             'SUBSCRPT_AREA_CODE_NM':'경기','HSSPLY_ADRES':'경기도 용인시',
             'RCRIT_PBLANC_DE':'2026-11-19',
             'SPSPLY_RCEPT_BGNDE':'2026-11-22',
             'PBLANC_URL':'https://www.applyhome.co.kr/ai/aia/test.do?foo=1'}
        models={('42','49'):[{'HOUSE_TY':'084','EXCLUSE_AR':'84.0','LTTOT_TOP_AMOUNT':'82000'}]}
        norm=mod.normalize(row,'apt',models)
        self.assertEqual(norm['models'][0]['priceManwon'],82000)
        self.assertEqual(norm['dates']['SPSPLY_RCEPT_BGNDE'],'2026-11-22')
        self.assertEqual(norm['region'],'경기')
        self.assertTrue(norm['url'].startswith('https://www.applyhome.co.kr/'))
        row['PBLANC_URL']='https://evil.example/steal'
        self.assertIsNone(mod.normalize(row,'apt',models)['url'])

if __name__=='__main__':unittest.main()
