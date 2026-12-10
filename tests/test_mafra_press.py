import json
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qsl, urlsplit
from benefit_monitor.collectors.html import ArticleLinks, collect

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures/mafra_press"
ROBOTS = b"User-Agent: *\nAllow: /\n"


def source(source_id="mafra_press"):
    definition = json.loads((ROOT / f"sources/{source_id}.json").read_text(encoding="utf-8"))
    return dict(id=definition["id"], **definition["collect"])


def parse(html):
    s = source()
    parser = ArticleLinks(s["html_url"], s["domains"], s["article_path_pattern"], s["keywords"],
                          s.get("require_any"), s.get("exclude_any"))
    parser.feed(html)
    return parser


class MafraPressTests(unittest.TestCase):
    """2026-12-10 approval: 농식품부 보도자료 via the 정책브리핑 press-release list filtered to 농식품부.

    The 농축산물 할인지원 site (sale.foodnuri.go.kr) refuses HTTPS behind a web firewall and links only over
    http, so the ministry's own press releases are the official channel for 농할·김장·성수품 discounts."""

    def test_source_reads_ministry_filtered_press_list(self):
        s = source()
        url = urlsplit(s["html_url"])
        self.assertEqual((url.scheme, url.hostname, url.path), ("https", "www.korea.kr", "/briefing/pressReleaseList.do"))
        self.assertEqual(dict(parse_qsl(url.query)), {"repCodeType": "정부부처", "repCode": "A00008"})
        self.assertEqual(s["domains"], ["www.korea.kr"])
        self.assertEqual(s["article_path_pattern"], "/briefing/pressReleaseView.do")
        self.assertTrue(s["allow_empty"])

    def test_ordinary_day_has_no_candidates(self):
        # 2026-12-10 page 1: ceremonies, budget, smart farming, FAO index. None is a discount.
        parser = parse((FIXTURES / "list.html").read_text(encoding="utf-8"))
        self.assertEqual(parser.seen, 20)
        self.assertEqual(parser.items, {})

    def test_past_discount_titles_become_candidates(self):
        titles = list(parse((FIXTURES / "search.html").read_text(encoding="utf-8")).items.values())
        for word in ("최대 50%", "환급행사", "대규모 할인", "김장대책(640억원)", "추석 성수품 공급"):
            self.assertTrue(any(word in t for t in titles), word)
        for word in ("예산 역대 최대", "숏폼 공모전", "국가봉사동물", "방한객"):
            self.assertFalse(any(word in t for t in titles), word)

    def test_press_detail_url_keeps_only_news_id(self):
        parser = parse('<a href="/briefing/pressReleaseView.do?newsId=7&amp;pageIndex=1&amp;repCodeType=정부부처'
                       '&amp;repCode=A00008&amp;startDate=2025-12-10&amp;endDate=2026-12-10&srchWord=&amp;period=">'
                       '<strong>한우세일 실시</strong></a>')
        self.assertEqual(list(parser.items), ["https://www.korea.kr/briefing/pressReleaseView.do?newsId=7"])

    def test_source_order_between_mss_press_and_mof_press(self):
        order = json.loads((ROOT / "sources/_config.json").read_text(encoding="utf-8"))["source_order"]
        self.assertEqual(order.index("mss_press") + 1, order.index("mafra_press"))
        self.assertEqual(order.index("mafra_press") + 1, order.index("mof_press"))

    def test_empty_day_is_success_but_broken_page_fails(self):
        with patch("benefit_monitor.collectors.html.fetch", side_effect=[ROBOTS, (FIXTURES / "list.html").read_bytes()]):
            self.assertEqual(collect(source()), [])
        with patch("benefit_monitor.collectors.html.fetch", side_effect=[ROBOTS, b"<html/>"]):
            with self.assertRaises(ValueError):
                collect(source())
        with patch("benefit_monitor.collectors.html.fetch", side_effect=[ROBOTS, (FIXTURES / "search.html").read_bytes()]):
            found = collect(source())
        self.assertTrue(found)
        self.assertTrue(all(item["source"] == "mafra_press" and item["needs_recheck"] for item in found))

    def test_same_run_reuses_korea_kr_robots(self):
        # government → mss_press → mafra_press share one robots read; mafra_press costs its list page only.
        policy = '<a href="/news/policyNewsView.do?newsId=1">상품권 안내</a>'.encode()
        mss = (ROOT / "tests/fixtures/mss_press/list.html").read_bytes()
        page = (FIXTURES / "search.html").read_bytes()
        robots = {}
        with patch("benefit_monitor.collectors.html.fetch", side_effect=[ROBOTS, policy, mss, page]) as fetch:
            collect(source("government"), robots)
            collect(source("mss_press"), robots)
            found = collect(source(), robots)
        self.assertEqual([c.args[0] for c in fetch.call_args_list],
                         ["https://www.korea.kr/robots.txt", source("government")["html_url"],
                          source("mss_press")["html_url"], source()["html_url"]])
        self.assertTrue(found)
        self.assertEqual(robots["mafra_press"], robots["government"])

    def test_disallowing_shared_robots_still_blocks(self):
        with patch("benefit_monitor.collectors.html.fetch") as fetch:
            with self.assertRaises(ValueError):
                collect(source(), {"//www.korea.kr": "User-Agent: *\nDisallow: /briefing/\n"})
        fetch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
