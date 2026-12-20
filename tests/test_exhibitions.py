import json
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from benefit_monitor.ai_review import research_pool
from benefit_monitor.collectors import exhibitions, public
from benefit_monitor.source_registry import build_config

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 20, tzinfo=ZoneInfo('Asia/Seoul'))
SOURCES = {s['id']: s for s in build_config(ROOT)['sources']}
LINK = '/MUSEUM/contents/M0202010000.do?schM=view&menuId=current&exhiSpThemId=17&listType=gallery'


def card(path=LINK, period='2026-12-01~2026-12-20', label='현재전시'):
    return f"""<a href="{path}"><span>국립중앙박물관</span></a>
        <div class="txt"><span class="label-type black">{label}</span>
        <span class="label-type black-4">테마전</span>
        <a href="{path}">도자기와 <b>그림</b></a><p class="date">{period}</p></div>"""


def show(key, code='130', venue='서울', **kwargs):
    return dict(exhId=key, exhTitle='작품 ' + key, exhPlaCd=code, exhPlaNm=venue,
                exhStDt='2026-12-20', exhEdDt='2027-02-28') | kwargs


class ExhibitionTests(unittest.TestCase):
    def run_source(self, key, pages, robot=b'User-agent: *\nAllow: /'):
        with patch.object(public, 'fetch', return_value=robot) as robots, \
                patch.object(exhibitions, 'fetch', side_effect=pages) as requests:
            items = public.collect(SOURCES[key], NOW)
            self.assertEqual(robots.call_count, 1)
            self.assertEqual(requests.call_count, len(pages))
        for item in items:
            self.assertTrue(item['needs_recheck'])
            self.assertNotIn('fee_status', item)
            self.assertNotIn('verified_at', item)
        self.assertEqual(research_pool(items, [], SOURCES, {})[0], items)
        return items

    def test_museum_current_title_not_poster_or_other_dates(self):
        body = (card() + card() + card(LINK.replace('17', '18'), label='예정전시')
                + card(LINK.replace('17', '19'), period='2026-01-10~2026-12-19')
                + card('https://example.com' + LINK) + card(LINK + '&next=1'))
        items = self.run_source('museum', [body.encode()])
        self.assertEqual([(i['title'], i['url']) for i in items],
                         [('도자기와 그림', 'https://www.museum.go.kr' + LINK)])

    def test_mmca_current_seoul_and_deoksugung_only(self):
        def listing(*rows):
            return json.dumps(dict(exhFlag='1', exhibitionsList=rows)).encode()
        items = self.run_source('mmca', [
            listing(show('1'), show('1'), show('2', '110', '과천'), show('1&next=2'),
                    show('3', exhStDt='2026-12-21'), show('4', exhEdDt='invalid')),
            listing(show('5', '120', '덕수궁'))])
        self.assertEqual([i['title'] for i in items], ['작품 1', '작품 5'])
        self.assertEqual(items[1]['url'], 'https://www.mmca.go.kr/exhibitions/exhibitionsDetail.do?exhFlag=1&exhId=5')
        self.assertIn('덕수궁', items[1]['summary'])

    def test_missing_markup_or_payload_is_a_failure(self):
        for key, body in [('museum', b'<html></html>'), ('mmca', b'{}')]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.run_source(key, [body])

    def test_robots_blocks_list_before_fetch_and_detail_before_review(self):
        with patch.object(public, 'fetch', return_value=b'User-agent: *\nDisallow: /'), \
                patch.object(exhibitions, 'fetch') as fetch, self.assertRaises(ValueError):
            public.collect(SOURCES['mmca'], NOW)
        fetch.assert_not_called()
        with self.assertRaises(ValueError):
            self.run_source('museum', [card().encode()], b'User-agent: *\nDisallow: /MUSEUM/contents/')
