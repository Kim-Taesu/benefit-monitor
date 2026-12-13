import unittest
from datetime import datetime
from unittest.mock import patch

from benefit_monitor import cost_policy
from benefit_monitor.collectors import public

NOW = datetime.fromisoformat('2026-11-04T01:00:00+09:00')
SH = dict(id='sh', domains=['www.i-sh.co.kr'], collector='sh_notice', boards=['rent'])
HERITAGE = dict(id='heritage', domains=['www.khs.go.kr', 'royal.khs.go.kr'], collector='heritage_events',
                regions=['서울'], include_next_month=True)

SH_LIST = '''<div id="listTb" class="listTable colRm"><table><tbody>
<tr><td>95</td><td class="txtL"><a href="#" onclick="javascript:getDetailView('304371');return false;"><span class="icoNew">NEW</span> 행복주택 예비자 계약결과 알림</a></td><td>공공주택공급부</td><td class="num">2026-05-14</td><td class="num">872</td></tr>
<tr><td>94</td><td class="txtL"><a href="#" onclick="javascript:getDetailView('304380');return false;">2026년 청년 매입임대주택 입주자 모집공고</a></td><td>매입임대부</td><td class="num">2026-11-03</td><td class="num">1,210</td></tr>
</tbody></table></div>'''

HERITAGE_XML = '''<?xml version="1.0" encoding="UTF-8"?><result>
<item><subTitle><![CDATA[궁중문화축전 야간 관람]]></subTitle><subPath>https://royal.khs.go.kr/event/1</subPath><sido>서울특별시</sido><gugun>종로구</gugun><sDate>20261101</sDate><eDate>20261130</eDate></item>
<item><subTitle>부산 행사</subTitle><subPath>https://royal.khs.go.kr/event/2</subPath><sido>부산광역시</sido><gugun>중구</gugun></item>
<item><subTitle>외부 링크 행사</subTitle><subPath>https://example.com/e</subPath><sido>서울특별시</sido><gugun>중구</gugun></item>
</result>'''.encode()

ALLOW = b'User-agent: *\nAllow: /'


class PublicCollectorTests(unittest.TestCase):
    def setUp(self):
        cost_policy.reset(60)

    def test_sh_keeps_open_looking_notices_only(self):
        def response(url, domains):
            return ALLOW if url.endswith('/robots.txt') else SH_LIST.encode()
        with patch('benefit_monitor.collectors.public.fetch', side_effect=response):
            items = public.collect(SH, NOW)
        self.assertEqual([i['url'] for i in items], [
            'https://www.i-sh.co.kr/app/lay2/program/S1T294C297/www/brd/m_247/view.do?multi_itm_seq=2&seq=304380'])
        self.assertTrue(items[0]['needs_recheck'])
        self.assertIn('[SH 주택임대] 2026년 청년 매입임대주택 입주자 모집공고', items[0]['title'])

    def test_sh_skips_cross_posted_and_business_notices(self):
        extra = SH_LIST.replace('</tbody>', """<tr><td>1</td><td><a onclick="getDetailView('304380')">2026년 청년 매입임대주택 입주자 모집공고</a></td><td>a</td><td>b</td><td>1</td></tr>
<tr><td>2</td><td><a onclick="getDetailView('311948')">2026년 제1차 건설약정방식 매입임대주택 매입공고</a></td><td>a</td><td>b</td><td>1</td></tr></tbody>""")
        def response(url, domains):
            return ALLOW if url.endswith('/robots.txt') else extra.encode()
        with patch('benefit_monitor.collectors.public.fetch', side_effect=response):
            items = public.collect(dict(SH, boards=['rent', 'sale']), NOW)
        self.assertEqual(len(items), 1)

    def test_sh_unexpected_markup_fails_closed(self):
        with patch('benefit_monitor.collectors.public.fetch', side_effect=[ALLOW, b'<html>maintenance</html>']):
            with self.assertRaises(ValueError):
                public.collect(SH, NOW)

    def test_robots_denial_blocks_collection(self):
        with patch('benefit_monitor.collectors.public.fetch', return_value=b'User-agent: *\nDisallow: /'):
            with self.assertRaises(ValueError):
                public.collect(SH, NOW)

    def test_heritage_filters_region_official_links_and_dedupes_months(self):
        def response(url, domains):
            return ALLOW if url.endswith('/robots.txt') else HERITAGE_XML
        with patch('benefit_monitor.collectors.public.fetch', side_effect=response) as fetch:
            items = public.collect(HERITAGE, NOW)
        self.assertEqual([i['url'] for i in items], ['https://royal.khs.go.kr/event/1'])
        self.assertTrue(any('searchMonth=12' in c.args[0] for c in fetch.call_args_list))

    def test_unknown_collector_rejected(self):
        with self.assertRaises(ValueError):
            public.collect(dict(SH, collector='paid_api'), NOW)


class HeritageDiagnosticsTests(unittest.TestCase):
    def test_no_allowed_link_and_malformed_xml_have_distinct_failure_categories(self):
        from benefit_monitor import operations
        for body, category in [(HERITAGE_XML, 'no_eligible_link'), (b'<result/>', 'parse_or_empty'),
                               (b'<result><item/></result>', 'parse_or_empty'), (b'<broken', 'parse_or_empty')]:
            with self.subTest(category=category), patch.object(public, 'fetch', side_effect=[ALLOW, body, body]):
                with self.assertRaises(ValueError) as raised:
                    public.collect(dict(HERITAGE, domains=['www.khs.go.kr']), NOW)
                self.assertEqual(operations.error_info(raised.exception)['category'], category)

    def test_namespace_preserves_allowed_detail(self):
        rows = public.parse_heritage_events(HERITAGE_XML.replace(b'<result>', b'<result xmlns="urn:test">'))
        self.assertEqual(rows[0]['url'], 'https://royal.khs.go.kr/event/1')


if __name__ == '__main__':
    unittest.main()
