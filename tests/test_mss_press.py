import json
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qsl, urlsplit
from benefit_monitor.collectors.html import ArticleLinks, collect

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures/mss_press"
ONNURI = "https://www.korea.kr/briefing/pressReleaseView.do?newsId=156792846"


def mss_source():
    definition = json.loads((ROOT / "sources/mss_press.json").read_text(encoding="utf-8"))
    return dict(id=definition["id"], **definition["collect"])


def parse(source, html):
    parser = ArticleLinks(source["html_url"], source["domains"], source["article_path_pattern"], source["keywords"],
                          source.get("require_any"), source.get("exclude_any"))
    parser.feed(html)
    return parser


class MssPressTests(unittest.TestCase):
    """2026-12-09 approval: 중기부 보도자료 via the 정책브리핑 press-release list filtered to 중기부.

    The 12-09 디지털 온누리상품권 10% special discount was a press release only; the 정책뉴스 list the
    government source reads never carried it, and the unfiltered press list gets 100+ posts a day."""

    def test_source_reads_ministry_filtered_press_list(self):
        source = mss_source()
        url = urlsplit(source["html_url"])
        self.assertEqual((url.scheme, url.hostname, url.path), ("https", "www.korea.kr", "/briefing/pressReleaseList.do"))
        self.assertEqual(dict(parse_qsl(url.query)), {"repCodeType": "정부부처", "repCode": "A00032"})
        self.assertEqual(source["domains"], ["www.korea.kr"])
        self.assertEqual(source["article_path_pattern"], "/briefing/pressReleaseView.do")
        self.assertTrue(source["allow_empty"])

    def test_onnuri_special_discount_becomes_candidate(self):
        parser = parse(mss_source(), (FIXTURES / "list.html").read_text(encoding="utf-8"))
        self.assertEqual(parser.seen, 20)
        self.assertEqual(parser.items[ONNURI], "연말 소비에 온기를 더한다... 디지털 온누리상품권 10% 특별 할인")
        # Investment, awards and budget news of the same ministry stay out.
        self.assertFalse(any("모태펀드" in title or "예산" in title for title in parser.items.values()))

    def test_press_detail_url_keeps_only_news_id(self):
        # The list repeats its own search state on each link; without trimming, the same release would get a
        # new URL whenever the date window moves and become a second candidate.
        source = mss_source()
        a = parse(source, '<a href="/briefing/pressReleaseView.do?newsId=1&amp;pageIndex=1&amp;repCodeType=정부부처'
                          '&amp;repCode=A00032&amp;startDate=2025-12-09&amp;endDate=2026-12-09&srchWord=&amp;period=">'
                          '<strong>상품권 할인</strong></a>')
        b = parse(source, '<a href="/briefing/pressReleaseView.do?newsId=1&amp;pageIndex=2&amp;startDate=2025-12-10'
                          '&amp;endDate=2026-12-10&amp;pWise=sub"><strong>상품권 할인</strong></a>')
        self.assertEqual(list(a.items), ["https://www.korea.kr/briefing/pressReleaseView.do?newsId=1"])
        self.assertEqual(list(a.items), list(b.items))

    def test_policy_news_urls_are_unchanged(self):
        parser = ArticleLinks("https://www.korea.kr/news/policyNewsList.do", ["www.korea.kr"], "/news/policyNewsView.do", ["할인"])
        parser.feed('<a href="/news/policyNewsView.do?newsId=148977492&amp;pWise=main">김장 할인</a>')
        self.assertEqual(list(parser.items), ["https://www.korea.kr/news/policyNewsView.do?newsId=148977492"])

    def test_source_order_runs_before_mof_press(self):
        order = json.loads((ROOT / "sources/_config.json").read_text(encoding="utf-8"))["source_order"]
        # mafra_press (2026-12-10) sits between them; both press lists run before mof_press and groceries.
        self.assertLess(order.index("mss_press"), order.index("mof_press"))

    def test_empty_day_is_success_but_broken_page_fails(self):
        source = mss_source()
        robots = b"User-Agent: *\nAllow: /\n"
        quiet = (FIXTURES / "list.html").read_text(encoding="utf-8")
        quiet = quiet.replace("할인", "안내").replace("상품권", "제도").replace("온누리", "전국").replace("무료", "직접")
        with patch("benefit_monitor.collectors.html.fetch", side_effect=[robots, quiet.encode("utf-8")]):
            self.assertEqual(collect(source), [])
        with patch("benefit_monitor.collectors.html.fetch", side_effect=[robots, b"<html/>"]):
            with self.assertRaises(ValueError):
                collect(source)
        page = (FIXTURES / "list.html").read_bytes()
        with patch("benefit_monitor.collectors.html.fetch", side_effect=[robots, page]):
            found = collect(source)
        self.assertIn(ONNURI, [item["url"] for item in found])
        self.assertTrue(all(item["source"] == "mss_press" and item["needs_recheck"] for item in found))

    def test_robots_timeout_stops_same_host_only_for_this_run(self):
        from urllib.error import URLError
        robots = {}
        with patch("benefit_monitor.collectors.html.fetch", side_effect=URLError(TimeoutError())) as fetch:
            with self.assertRaises(URLError):
                collect(mss_source(), robots)
            with self.assertRaises(TimeoutError):
                collect(dict(mss_source(), id="mafra_press"), robots)
            self.assertEqual(fetch.call_count, 1)
            with self.assertRaises(URLError):
                collect(mss_source(), {})
            self.assertEqual(fetch.call_count, 2)

    def test_same_run_reuses_korea_kr_robots(self):
        # government reads www.korea.kr robots first in the same run; mss_press then costs the list page only.
        definition = json.loads((ROOT / "sources/government.json").read_text(encoding="utf-8"))
        government = dict(id="government", **definition["collect"])
        robots_text = b"User-Agent: *\nAllow: /\n"
        policy = b'<a href="/news/policyNewsView.do?newsId=1">\xec\x83\x81\xed\x92\x88\xea\xb6\x8c \xec\x95\x88\xeb\x82\xb4</a>'
        page = (FIXTURES / "list.html").read_bytes()
        robots = {}
        with patch("benefit_monitor.collectors.html.fetch", side_effect=[robots_text, policy, page]) as fetch:
            collect(government, robots)
            found = collect(mss_source(), robots)
        self.assertEqual([c.args[0] for c in fetch.call_args_list],
                         ["https://www.korea.kr/robots.txt", government["html_url"], mss_source()["html_url"]])
        self.assertIn(ONNURI, [item["url"] for item in found])
        # Both keep their own robots text for collect_more (page 2).
        self.assertEqual(robots["government"], robots["mss_press"])

    def test_robots_not_shared_without_run_state_or_across_hosts(self):
        robots_text = b"User-Agent: *\nAllow: /\n"
        page = (FIXTURES / "list.html").read_bytes()
        with patch("benefit_monitor.collectors.html.fetch", side_effect=[robots_text, page]) as fetch:
            collect(mss_source())
        self.assertEqual(fetch.call_count, 2)
        robots = {"other": "User-Agent: *\nAllow: /\n"}  # a page-1 robots of another host
        with patch("benefit_monitor.collectors.html.fetch", side_effect=[robots_text, page]) as fetch:
            collect(mss_source(), robots)
        self.assertEqual(fetch.call_args_list[0].args[0], "https://www.korea.kr/robots.txt")

    def test_disallowing_shared_robots_still_blocks(self):
        robots = {"//www.korea.kr": "User-Agent: *\nDisallow: /briefing/\n"}
        with patch("benefit_monitor.collectors.html.fetch") as fetch:
            with self.assertRaises(ValueError):
                collect(mss_source(), robots)
        fetch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
