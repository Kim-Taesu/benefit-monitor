"""정책브리핑 보도자료 원문 읽기(2026-12-09 승인): 화면에는 본문이 없어 첨부 HWPX를 본문으로 읽는다."""
import io
import json
from datetime import datetime
from pathlib import Path
import tempfile
import unittest
import zipfile
from unittest.mock import patch
from urllib.error import HTTPError
from zoneinfo import ZoneInfo

from benefit_monitor import cost_policy
from benefit_monitor.collectors.body import extract_body
from benefit_monitor.official_reader import OfficialReader, hwpx_text, page_published, press_attachment, press_view

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'tests' / 'fixtures' / 'korea_press'
NOW = datetime(2026, 12, 9, 17, tzinfo=ZoneInfo('Asia/Seoul'))
URL = 'https://www.korea.kr/briefing/pressReleaseView.do?newsId=156792846'
DOWNLOAD = 'https://www.korea.kr/common/download.do?fileId=198605934&tblKey=GMN'
VIEW = (FIXTURES / 'view.html').read_text(encoding='utf-8')
HWPX = (FIXTURES / 'release.hwpx').read_bytes()


class Response(io.BytesIO):
    def __init__(self, body, content_type):
        super().__init__(body)
        self.headers = {'Content-Type': content_type}


def hwpx(*sections, mimetype=b'application/hwp+zip'):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        archive.writestr('mimetype', mimetype)
        for number, xml in sections:
            archive.writestr(f'Contents/section{number}.xml', xml)
    return buffer.getvalue()


def section(*paragraphs):
    ns = 'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph"'
    return f'<hs:sec xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" {ns}>{"".join(paragraphs)}</hs:sec>'


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=ROOT); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        config = {'sources': [{'id': 'mss_press', 'domains': ['www.korea.kr'], 'routes': [], 'feed_url': None}]}
        (self.root / 'sources.yaml').write_text(json.dumps(config))
        cost_policy.reset(100)
        self.calls = []

    def read(self, page=VIEW, attachment=None, robots=b'User-agent: *\nAllow: /'):
        def opener(request):
            url = request.full_url
            self.calls.append(url)
            if url.endswith('/robots.txt'):
                return Response(robots, 'text/plain')
            if url == DOWNLOAD:
                if isinstance(attachment, Exception):
                    raise attachment
                return Response(HWPX if attachment is None else attachment, 'application/x-download')
            return Response(page.encode(), 'text/html;charset=UTF-8')
        with patch('benefit_monitor.official_reader.network_open', side_effect=opener):
            return OfficialReader(self.root, NOW).read({'source': 'mss_press', 'url': URL, 'title': 'x'})

    def test_release_text_comes_from_the_attached_hwpx(self):
        doc = self.read()
        self.assertEqual(self.calls, ['https://www.korea.kr/robots.txt', URL, DOWNLOAD])
        self.assertIn('특별 할인 판매는 12월 10일 00시 30분부터 12월 31일 23시 30분까지 진행한다.', doc['body'])
        self.assertIn('특별 할인 구매 한도는 1인당 누적 100만원으로', doc['body'])
        self.assertIn('별도 신청 없이 행사 기간 중 디지털온누리 앱에서 상품권을 구매하면 자동으로 적용된다.', doc['body'])
        self.assertIn('첨부 보도자료 261209_보도자료_연말_소비에_온기를_더한다_디지털_온누리상품권_10%_특별할인.hwpx', doc['body'])
        self.assertEqual(doc['published_at'], '2026-12-09')
        self.assertEqual(doc['extraction_scope'], 'collectors.body:main+korea_press_hwpx')
        # One paragraph per line, so the model's numbered segments follow the release's own sentences.
        self.assertIn('\n합계\n', doc['body'])

    def test_page_chrome_after_the_release_does_not_change_the_hash(self):
        first = self.read()['body_hash']
        self.temp.cleanup(); self.setUp()
        changed = VIEW.replace('실시간 인기뉴스', '실시간 인기뉴스 다른 기사 목록 12.10. 07:00 기준')
        self.assertNotEqual(changed, VIEW)
        doc = self.read(page=changed)
        self.assertEqual(doc['body_hash'], first)
        self.assertNotIn('실시간 인기뉴스', doc['body'])

    def test_missing_attachment_is_a_read_error_not_a_removed_page(self):
        with self.assertRaises(ValueError) as caught:
            self.read(attachment=HTTPError(DOWNLOAD, 404, 'Not Found', None, None))
        self.assertNotIsInstance(caught.exception, HTTPError)
        self.assertEqual(str(caught.exception), 'press attachment HTTP 404')

    def test_attachment_that_is_not_hwpx_is_refused(self):
        with self.assertRaises(ValueError):
            self.read(attachment=b'%PDF-1.7 not a zip')
        with self.assertRaises(ValueError):
            self.read(attachment=hwpx((0, section()), mimetype=b'application/zip'))

    def test_robots_refusing_downloads_keeps_the_page_only(self):
        doc = self.read(robots=b'User-agent: *\nDisallow: /common/download.do')
        self.assertNotIn(DOWNLOAD, self.calls)
        self.assertEqual(doc['extraction_scope'], 'collectors.body:main')
        self.assertNotIn('00시 30분부터', doc['body'])


    def recheck(self, approved, budget=100):
        from benefit_monitor import operations
        cost_policy.reset(budget)
        def opener(request):
            self.calls.append(request.full_url)
            if request.full_url.endswith('/robots.txt'):
                return Response(b'User-agent: *\nAllow: /', 'text/plain')
            if request.full_url == DOWNLOAD:
                return Response(HWPX, 'application/x-download')
            return Response(VIEW.encode(), 'text/html;charset=UTF-8')
        later = NOW.replace(hour=23)
        (self.root / 'cache/ai_review/http.json').unlink(missing_ok=True)
        with patch('benefit_monitor.official_reader.network_open', side_effect=opener):
            return operations.check_bodies({}, [], {'mss_press': {'id': 'mss_press', 'domains': ['www.korea.kr']}}, later, 5,
                                           auto=approved, reader=OfficialReader(self.root, later))

    def test_daily_recheck_reads_the_attachment_and_counts_it_in_the_budget(self):
        from test_auto_release import CID, record
        baseline = self.read()['body_hash']
        documents = [dict(url=URL, body_hash=baseline, title='온누리'), dict(url=URL + '&x=1', body_hash='2' * 64, title='')]
        def approved():
            return {CID: record(source='mss_press', url=URL, valid_until='2026-12-31',
                                review=dict(documents=documents, checked_at=NOW.isoformat()))}
        self.calls.clear()
        records = approved()
        self.assertEqual(self.recheck(records), [])
        self.assertEqual(self.calls, ['https://www.korea.kr/robots.txt', URL, DOWNLOAD])
        self.assertNotIn('status', records[CID])
        self.assertEqual(records[CID]['review']['checked_at'], NOW.replace(hour=23).isoformat())
        # robots + page + attachment: two requests left is not enough, so nothing is read.
        self.calls.clear()
        records = approved()
        errors = self.recheck(records, budget=2)
        self.assertEqual(self.calls, [])
        self.assertEqual([e['category'] for e in errors], ['budget_exhausted'])
        self.assertNotIn('status', records[CID])


class HelperTests(unittest.TestCase):
    def test_first_hwpx_attachment_of_the_release_is_chosen(self):
        self.assertEqual(press_attachment(VIEW, URL),
                         (DOWNLOAD, '261209_보도자료_연말_소비에_온기를_더한다_디지털_온누리상품권_10%_특별할인.hwpx'))
        # Other pages, other hosts and other paths are never followed.
        self.assertIsNone(press_attachment(VIEW, 'https://www.korea.kr/news/policyNewsView.do?newsId=1'))
        self.assertIsNone(press_attachment(VIEW, 'http://www.korea.kr/briefing/pressReleaseView.do?newsId=1'))
        offsite = '<a href="https://example.com/common/download.do?fileId=1">a.hwpx</a>'
        self.assertIsNone(press_attachment(offsite, URL))
        self.assertIsNone(press_attachment('<a href="/common/download.do?fileId=1">a.pdf</a>', URL))

    def test_press_view_and_posting_date(self):
        self.assertTrue(press_view(URL))
        self.assertFalse(press_view('https://www.korea.kr/briefing/pressReleaseList.do'))
        self.assertEqual(page_published(VIEW, URL), '2026-12-09')
        # The JSON-LD date is read only on the press release view.
        self.assertIsNone(page_published(VIEW, 'https://www.korea.kr/news/policyNewsView.do?newsId=1'))
        self.assertIsNone(page_published('<p>본문</p>', URL))

    def test_press_view_body_ends_before_the_page_chrome(self):
        text, mode = extract_body(VIEW, URL)
        self.assertEqual(mode, 'main')
        self.assertTrue(text.endswith('“이 자료는 중소벤처기업부의 보도자료를 전재하여 제공함을 알려드립니다.”'))
        self.assertNotIn('실시간 인기뉴스', text)
        # Other www.korea.kr pages keep their whole main region.
        self.assertIn('실시간 인기뉴스', extract_body(VIEW, 'https://www.korea.kr/news/policyNewsView.do?newsId=1')[0])

    def test_hwpx_paragraphs_in_section_order_with_table_cells_on_their_own_lines(self):
        cell = '<hp:tbl><hp:tc><hp:subList><hp:p><hp:run><hp:t>칸</hp:t></hp:run></hp:p></hp:subList></hp:tc></hp:tbl>'
        raw = hwpx((10, section('<hp:p><hp:run><hp:t>셋째</hp:t></hp:run></hp:p>')),
                   (2, section('<hp:p><hp:run><hp:t>둘</hp:t></hp:run><hp:run><hp:t>째  쪽</hp:t></hp:run></hp:p>')),
                   (0, section(f'<hp:p><hp:run><hp:t>첫째</hp:t>{cell}</hp:run></hp:p><hp:p><hp:run><hp:t> </hp:t></hp:run></hp:p>')))
        self.assertEqual(hwpx_text(raw), '첫째\n칸\n둘째 쪽\n셋째')

    def test_hwpx_limits(self):
        with self.assertRaises(ValueError):
            hwpx_text(hwpx())
        with patch('benefit_monitor.official_reader.HWPX_XML_LIMIT', 10):
            with self.assertRaises(ValueError):
                hwpx_text(hwpx((0, section('<hp:p><hp:run><hp:t>긴 문단</hp:t></hp:run></hp:p>'))))
        many = section(*(f'<hp:p><hp:run><hp:t>{"가" * 99}</hp:t></hp:run></hp:p>' for _ in range(100)))
        self.assertEqual(len(hwpx_text(hwpx((0, many)))), 60 * 99 + 59)  # 60 whole paragraphs, never a cut one


if __name__ == '__main__':
    unittest.main()
