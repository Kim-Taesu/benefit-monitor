import io
import json
from datetime import datetime
from pathlib import Path
import tempfile
import traceback
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from zoneinfo import ZoneInfo

from benefit_monitor import cost_policy, eshare_api
from benefit_monitor.collectors import public
from benefit_monitor.official_reader import OfficialReader

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 8, 9, tzinfo=ZoneInfo('Asia/Seoul'))
KEY = 'abcdef0123456789abcdef0123456789'
DOMAINS = ['www.eshare.go.kr', 'www.gwanak.go.kr']
ESHARE = dict(id='eshare', domains=DOMAINS, collector='eshare')
NATIVE_URL = 'https://www.eshare.go.kr/UserPortal/Upv/UprResrcFacl/index.do?rsrc_no={}'
GWANAK_URL = 'https://www.gwanak.go.kr/site/edu/lecture/Lecture_View.do?clIdx={}'
YOGA_INTRO = ('<div>* 요가9시 요일 : 월 · 목 시간 : 8:50~9:50 장소 : 3층 강당 수강료 : 3개월 기준 60,000원 '
              '(경로우대 20% 할인, 수급자 면제)</div>&nbsp;<img src="/x.jpg">​')


def detail(no, url, inst='3150045', upd='2026-12-01', intro='', atpn='', **extra):
    row = dict(rsrcNo=no, rsrcNm='강좌 ' + no, rsrcClsCd='040100', rsrcClsNm='교양/학습프로그램', rsrcInstCd=inst,
               rsrcInstNm='서울특별시 성북구 정릉4동', usePsblYn='Y', freeYn='Y', delYn='N', rsrcAprvYn='Y',
               updYmd=upd, instUrlAddr=url, rsrcIntr=intro, atpn=atpn, addr='서울 성북구 정릉로 1', daddr='3층 강당')
    row.update(extra)
    return row


class Response(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): return False


class Api:
    """Fake 공유누리 OPEN API: list pages and a detail endpoint keyed by rsrcNo."""
    def __init__(self, listed, details):
        self.listed, self.details, self.calls = listed, {d['rsrcNo']: d for d in details}, []

    def __call__(self, request):
        body = json.loads(request.data)
        self.calls.append((request.get_method(), request.full_url, body, dict(request.header_items())))
        if '/rsrc/list/040000/' in request.full_url:
            page = body['pageNo']
            rows = self.listed[(page - 1) * 100:page * 100]
            return Response(json.dumps(dict(resultCode='OK', resultMsg='정상', resultCount=len(self.listed), data=rows)).encode())
        rows = [self.details[n] for n in body['rsrcNoList'] if n in self.details]
        return Response(json.dumps(dict(resultCode='OK', resultMsg='정상', data=rows)).encode())


def listed(details):
    return [dict(rsrcNo=d['rsrcNo'], rsrcNm=d['rsrcNm'], instUrlAddr=d['instUrlAddr']) for d in details]


class CollectorTests(unittest.TestCase):
    def setUp(self):
        cost_policy.reset(60)
        patcher = patch.dict('os.environ', {eshare_api.ENV: KEY})
        patcher.start(); self.addCleanup(patcher.stop)

    def collect(self, details, rows=None):
        api = Api(rows if rows is not None else listed(details), details)
        with patch('benefit_monitor.eshare_api.network_open', side_effect=api):
            return public.collect(ESHARE, NOW), api

    def test_posts_json_with_key_in_path_and_keeps_usable_allowlisted_courses(self):
        rows = [
            detail('N1', NATIVE_URL.format('N1'), intro=YOGA_INTRO),
            detail('N2', NATIVE_URL.format('N2'), intro='<img src="/only-image.jpg">'),  # image only: no text
            detail('G1', GWANAK_URL.format('L1'), inst='ZZ00051', upd='2026-12-06', rsrcInstNm='관악구 종합강좌'),
            detail('X1', 'https://www.gangnam.go.kr/lecture/1', inst='X'),  # host not allowlisted
            detail('H1', 'http://www.gwanak.go.kr/lecture/2', inst='ZZ00051'),  # not https
            detail('D1', NATIVE_URL.format('D1'), intro=YOGA_INTRO, delYn='Y'),
            detail('U1', NATIVE_URL.format('U1'), intro=YOGA_INTRO, usePsblYn='N'),
        ]
        items, api = self.collect(rows)
        self.assertEqual([i['url'] for i in items], [GWANAK_URL.format('L1'), NATIVE_URL.format('N1')])
        self.assertEqual(items[1]['title'], '[공유누리] 강좌 N1 · 서울특별시 성북구 정릉4동')
        self.assertTrue(all(i['needs_recheck'] and i['source'] == 'eshare' for i in items))
        self.assertTrue(all('fee_status' not in i for i in items))  # freeYn is not trusted for fees
        method, url, body, headers = api.calls[0]
        self.assertEqual(method, 'POST')
        self.assertEqual(url, 'https://www.eshare.go.kr/eshare-openapi/rsrc/list/040000/' + KEY)
        self.assertEqual(body, dict(pageNo=1, numOfRows=100, ctpvCd='11', updBgngYmd='20261108', updEndYmd='20261208'))
        self.assertEqual(headers['Content-type'], 'application/json')
        # Detail is asked only for list rows whose institution page is on an allowlisted host.
        self.assertEqual(api.calls[1][2], dict(rsrcNoList=['N1', 'N2', 'G1', 'D1', 'U1']))
        self.assertEqual(len(api.calls), 2)
        self.assertEqual(cost_policy.budget.used, 0)  # its own approved budget, not the shared 95

    def test_newest_first_with_five_per_institution_and_twenty_in_all(self):
        rows = [detail(f'G{n:03d}', GWANAK_URL.format(n), inst='ZZ00051', upd='2026-12-06') for n in range(30)]
        rows += [detail(f'N{n:03d}', NATIVE_URL.format(f'N{n:03d}'), inst=f'I{n}', upd='2026-11-20', intro=YOGA_INTRO)
                 for n in range(30)]
        items, api = self.collect(rows)
        self.assertEqual(len(items), 20)
        gwanak = [i for i in items if 'gwanak' in i['url']]
        self.assertEqual(len(gwanak), 5)
        self.assertEqual(items[0]['url'], GWANAK_URL.format(29))  # newest updYmd, then rsrcNo descending
        # 60 rows: one list page (fewer than 100 rows ends paging), two detail batches of 50 and 10.
        self.assertEqual([len(c[2].get('rsrcNoList', [])) for c in api.calls], [0, 50, 10])

    def test_list_paging_stops_at_the_cap(self):
        rows = [detail(f'Z{n:03d}', 'https://www.gangnam.go.kr/l/' + str(n), inst='X') for n in range(450)]
        api = Api(listed(rows), rows)
        with patch('benefit_monitor.eshare_api.network_open', side_effect=api), self.assertRaises(ValueError):
            public.collect(ESHARE, NOW)  # nothing on an allowlisted host: no candidate
        # list pages 1..3 only; no detail call for hosts outside the allowlist
        self.assertEqual([c[2].get('pageNo') for c in api.calls], [1, 2, 3])

    def test_missing_key_makes_no_request(self):
        with patch.dict('os.environ', {eshare_api.ENV: ''}), \
                patch('benefit_monitor.eshare_api.network_open') as opener, self.assertRaises(ValueError) as caught:
            public.collect(ESHARE, NOW)
        opener.assert_not_called()
        self.assertIn('ESHARE_API_KEY', str(caught.exception))

    def test_http_error_never_carries_the_key_and_is_not_a_gone_page(self):
        def fail(request):
            raise HTTPError(request.full_url, 401, 'Unauthorized', {}, io.BytesIO(b'{}'))
        with patch('benefit_monitor.eshare_api.network_open', side_effect=fail), self.assertRaises(ValueError) as caught:
            public.collect(ESHARE, NOW)
        error = caught.exception
        # 401/403 from the API means a key or approval problem, never a removed page (GONE_CODES withdraw items).
        self.assertNotIsInstance(error, HTTPError)
        self.assertIn('http_401', str(error))
        self.assertTrue(error.__suppress_context__)
        self.assertNotIn(KEY, ''.join(traceback.format_exception(error)))

    def test_redirect_is_not_a_moved_page_and_drops_its_target(self):
        from benefit_monitor.research_probe import RedirectBlocked
        def moved(request):
            raise RedirectBlocked(302, request.full_url + '/maintenance')
        with patch('benefit_monitor.eshare_api.network_open', side_effect=moved), self.assertRaises(ValueError) as caught:
            public.collect(ESHARE, NOW)
        # check_auto withdraws approved items on RedirectBlocked; an API redirect is a service problem.
        self.assertNotIsInstance(caught.exception, RedirectBlocked)
        self.assertIn('redirect', str(caught.exception))
        self.assertNotIn(KEY, ''.join(traceback.format_exception(caught.exception)))

    def test_result_code_failure_is_reported_without_the_key(self):
        def denied(request):
            return Response(json.dumps(dict(resultCode='INVALID AUTHORIZED', resultMsg='잘못된권한')).encode())
        with patch('benefit_monitor.eshare_api.network_open', side_effect=denied), self.assertRaises(ValueError) as caught:
            public.collect(ESHARE, NOW)
        self.assertIn('INVALID AUTHORIZED', str(caught.exception))
        self.assertNotIn(KEY, str(caught.exception))

    def test_collection_budget_stops_the_run(self):
        rows = [detail(f'G{n:03d}', GWANAK_URL.format(n), inst=f'I{n}') for n in range(300)]
        api = Api(listed(rows), rows)
        with patch.object(eshare_api, 'COLLECT_LIMIT', 4), \
                patch('benefit_monitor.eshare_api.network_open', side_effect=api), self.assertRaises(RuntimeError):
            public.collect(ESHARE, NOW)
        self.assertEqual(len(api.calls), 4)

    def test_worst_case_collection_fits_its_budget(self):
        lists = eshare_api.MAX_LIST_PAGES
        details = -(-lists * eshare_api.ROWS // eshare_api.DETAIL_BATCH)
        self.assertLessEqual(lists + details, eshare_api.COLLECT_LIMIT)
        # Approved 100 a day: two collection runs (listing + a fresh reader each) and the AI run's daily reads.
        self.assertLessEqual(2 * (eshare_api.COLLECT_LIMIT + eshare_api.READ_DAILY) + eshare_api.READ_DAILY, 100)


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=ROOT); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        config = {'sources': [{'id': 'eshare', 'domains': DOMAINS, 'routes': [], 'feed_url': None}]}
        (self.root / 'sources.yaml').write_text(json.dumps(config))
        cost_policy.reset(100)
        patcher = patch.dict('os.environ', {eshare_api.ENV: KEY})
        patcher.start(); self.addCleanup(patcher.stop)

    def read(self, url, api, now=NOW):
        with patch('benefit_monitor.eshare_api.network_open', side_effect=api), \
                patch('benefit_monitor.official_reader.network_open', side_effect=AssertionError('page fetched')):
            return OfficialReader(self.root, now).read({'source': 'eshare', 'url': url, 'title': 'x'})

    def test_resource_page_is_read_from_the_api_detail(self):
        url = NATIVE_URL.format('N1')
        api = Api([], [detail('N1', url, intro=YOGA_INTRO, atpn='<p>신분증 지참</p>')])
        doc = self.read(url, api)
        self.assertEqual(api.calls[0][2], dict(rsrcNoList=['N1']))
        self.assertIn('수강료 : 3개월 기준 60,000원', doc['body'])
        self.assertIn('주의사항: 신분증 지참', doc['body'])
        self.assertIn('위치: 서울 성북구 정릉로 1 3층 강당', doc['body'])
        self.assertNotIn('<', doc['body'])
        self.assertNotIn('​', doc['body'])
        self.assertNotIn('무료', doc['body'])  # freeYn is not part of the evidence
        self.assertEqual((doc['requested_url'], doc['final_url'], doc['source_id']), (url, url, 'eshare'))
        self.assertEqual(doc['extraction_scope'], 'eshare_openapi:detail')
        self.assertIsNone(doc['published_at'])
        self.assertNotIn(KEY, json.dumps(doc))
        self.assertEqual(cost_policy.budget.used, 0)
        again = self.read(url, api)  # six-hour page cache
        self.assertEqual(again['body_hash'], doc['body_hash'])
        self.assertEqual(len(api.calls), 1)

    def test_removed_or_closed_resource_reads_as_gone(self):
        for row in ([], [detail('N1', NATIVE_URL.format('N1'), intro=YOGA_INTRO, delYn='Y')],
                    [detail('N1', NATIVE_URL.format('N1'), intro=YOGA_INTRO, usePsblYn='N')]):
            with self.subTest(row=row), self.assertRaises(HTTPError) as caught:
                self.read(NATIVE_URL.format('N1'), Api([], row))
            caught.exception.close()
            self.assertEqual(caught.exception.code, 404)
            self.assertNotIn(KEY, str(caught.exception.url))

    def test_api_auth_failure_does_not_withdraw_the_item(self):
        def fail(request):
            raise HTTPError(request.full_url, 401, 'Unauthorized', {}, io.BytesIO(b'{}'))
        with self.assertRaisesRegex(ValueError, 'http_401') as caught:
            self.read(NATIVE_URL.format('N1'), fail)
        self.assertNotIsInstance(caught.exception, HTTPError)
        self.assertNotIn(KEY, ''.join(traceback.format_exception(caught.exception)))

    def test_image_only_resource_is_insufficient(self):
        url = NATIVE_URL.format('N2')
        with self.assertRaisesRegex(ValueError, 'insufficient official body'):
            self.read(url, Api([], [detail('N2', url, intro='<img src="/a.jpg">')]))

    def test_other_eshare_pages_stay_unread(self):
        with self.assertRaisesRegex(ValueError, 'robots denies URL'):
            self.read('https://www.eshare.go.kr/UserPortal/adv/unifdSearch/UnifiedSearchMainView.do', Api([], []))

    def test_prefetch_reads_fifty_resources_in_one_call(self):
        urls = [NATIVE_URL.format(f'N{n}') for n in range(60)]
        api = Api([], [detail(f'N{n}', NATIVE_URL.format(f'N{n}'), intro=YOGA_INTRO) for n in range(59)])  # N59 removed
        with patch('benefit_monitor.eshare_api.network_open', side_effect=api), \
                patch('benefit_monitor.official_reader.network_open', side_effect=AssertionError('page fetched')):
            reader = OfficialReader(self.root, NOW)
            reader.prefetch_eshare(urls + urls[:3] + ['https://www.gwanak.go.kr/site/edu/lecture/Lecture_View.do?clIdx=1'])
            self.assertEqual([len(c[2]['rsrcNoList']) for c in api.calls], [50, 10])
            docs = [reader.read({'source': 'eshare', 'url': u, 'title': ''}) for u in urls[:59]]
            with self.assertRaises(HTTPError) as caught:
                reader.read({'source': 'eshare', 'url': urls[59], 'title': ''})
            caught.exception.close()
            reader.prefetch_eshare(urls[:5])  # read within six hours: nothing to ask
        self.assertEqual(caught.exception.code, 404)  # missing from a good answer: removed
        self.assertEqual(len(api.calls), 2)
        self.assertIn('수강료', docs[0]['body'])

    def test_failed_prefetch_leaves_each_read_to_try_alone(self):
        def down(request):
            raise HTTPError(request.full_url, 503, 'Unavailable', {}, io.BytesIO(b''))
        url = NATIVE_URL.format('N1')
        with patch('benefit_monitor.eshare_api.network_open', side_effect=down):
            OfficialReader(self.root, NOW).prefetch_eshare([url])  # never raises
        doc = self.read(url, Api([], [detail('N1', url, intro=YOGA_INTRO)]))
        self.assertIn('수강료', doc['body'])

    def test_approved_records_are_prefetched_before_the_recheck(self):
        from benefit_monitor import operations
        url = NATIVE_URL.format('N1')

        class Reader:
            root, state, urls = self.root, {'hosts': {}}, []
            def prefetch_eshare(self, urls): self.urls += urls
            def read(self, candidate, cooldown_on_failure=True): raise ValueError('stop')
        reader = Reader()
        approved = {'c' * 24: {'source': 'eshare', 'url': url}}
        with patch('benefit_monitor.auto_release.recheck_targets', return_value=['c' * 24]), \
                patch('benefit_monitor.auto_release.rule_withdrawals', return_value={}):
            operations.check_auto(approved, {}, {}, NOW, reader)
        self.assertEqual(reader.urls, [url])

    def test_daily_read_cap_is_counted_per_seoul_day(self):
        rows = [detail(f'N{n}', NATIVE_URL.format(f'N{n}'), intro=YOGA_INTRO) for n in range(eshare_api.READ_DAILY + 1)]
        api = Api([], rows)
        for n in range(eshare_api.READ_DAILY):
            self.read(NATIVE_URL.format(f'N{n}'), api)
        with self.assertRaisesRegex(RuntimeError, 'budget'):
            self.read(NATIVE_URL.format(f'N{eshare_api.READ_DAILY}'), api)
        tomorrow = datetime(2026, 12, 9, 0, 30, tzinfo=ZoneInfo('Asia/Seoul'))
        self.read(NATIVE_URL.format(f'N{eshare_api.READ_DAILY}'), api, now=tomorrow)
        self.assertEqual(len(api.calls), eshare_api.READ_DAILY + 1)


if __name__ == '__main__':
    unittest.main()

class CollectionRetryTests(unittest.TestCase):
    @patch.object(eshare_api, 'sleep')
    def test_transient_failure_and_limits(self, sleep):
        for limit, errors, expected in [
            (2, [TimeoutError(), Response(b'{"resultCode":"OK"}')], 2),
            (2, [ConnectionResetError(), TimeoutError()], 2),
            (1, [TimeoutError()], 1),
            (2, [eshare_api.URLError('TLS')], 1),
        ]:
            budget = eshare_api.Budget(limit)
            with patch.object(eshare_api, 'network_open', side_effect=errors):
                if isinstance(errors[-1], Exception):
                    with self.assertRaises(type(errors[-1])):
                        eshare_api._collect_call(eshare_api.EDU_LIST, {}, KEY, budget)
                else:
                    self.assertEqual(eshare_api._collect_call(eshare_api.EDU_LIST, {}, KEY, budget), [])
            self.assertEqual(budget.used, expected)
