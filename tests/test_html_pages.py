"""Page 2 of HTML listings (html_pages 2, approved 2026-11-30 for 정책브리핑)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from benefit_monitor import cost_policy, source_registry
from benefit_monitor.collectors import html

ROBOTS = b"User-agent: *\nAllow: /\n"
SOURCE = dict(id="government", html_url="https://www.korea.kr/news/policyNewsList.do", domains=["www.korea.kr"],
              article_path_pattern="/news/policyNewsView.do", keywords=["할인", "지원"], html_pages=2,
              html_page_param="pageIndex")
PAGE1 = '<a href="/news/policyNewsView.do?newsId=1&pWise=sub">1페이지 할인 안내</a>'
PAGE2 = ('<a href="/news/policyNewsView.do?newsId=148974868">김장재료 수급안정대책 발표…640억 원 투입, 최대 50% 할인</a>'
         '<a href="/news/policyNewsView.do?newsId=2">공공기관 이전 발표</a>'
         '<a href="/news/policyNewsView.do?newsId=1&pWise=mostViewNewsSub">1페이지 할인 안내</a>')
KIMJANG = "https://www.korea.kr/news/policyNewsView.do?newsId=148974868"


class PageUrlTests(unittest.TestCase):
    def test_page_parameter_is_added_or_replaced(self):
        self.assertEqual(html.page_url(SOURCE, 2), "https://www.korea.kr/news/policyNewsList.do?pageIndex=2")
        source = dict(SOURCE, html_url="https://www.korea.kr/news/policyNewsList.do?a=1&pageIndex=1")
        self.assertEqual(html.page_url(source, 2), "https://www.korea.kr/news/policyNewsList.do?a=1&pageIndex=2")


class CollectMoreTests(unittest.TestCase):
    def setUp(self):
        cost_policy.reset(10)
        self.addCleanup(cost_policy.reset)

    def page_one(self):
        robots = {}
        with patch("benefit_monitor.collectors.html.fetch", side_effect=[ROBOTS, PAGE1.encode()]):
            items = html.collect(SOURCE, robots)
        # Per source for collect_more, and per host so a later source on www.korea.kr reuses it (2026-12-09).
        self.assertEqual(robots, {"government": ROBOTS.decode(), "//www.korea.kr": ROBOTS.decode()})
        return items, robots

    def test_page_two_reuses_robots_and_drops_page_one_urls(self):
        items, robots = self.page_one()
        with patch("benefit_monitor.collectors.html.fetch", return_value=PAGE2.encode()) as fetch:
            more, rows = html.collect_more([SOURCE], robots, [i["url"] for i in items])
        self.assertEqual([c.args[0] for c in fetch.call_args_list], ["https://www.korea.kr/news/policyNewsList.do?pageIndex=2"])
        self.assertEqual([i["url"] for i in more], [KIMJANG])
        self.assertTrue(more[0]["needs_recheck"])
        self.assertNotIn("verified_at", more[0])
        self.assertEqual((rows[0]["source"], rows[0]["status"], rows[0]["candidates_count"]), ("government", "checked", 1))

    def test_skipped_when_budget_cannot_cover_every_page(self):
        _, robots = self.page_one()
        while cost_policy.budget.used < cost_policy.budget.limit:
            cost_policy.budget.consume()
        with patch("benefit_monitor.collectors.html.fetch") as fetch:
            more, rows = html.collect_more([SOURCE], robots, [])
        fetch.assert_not_called()
        self.assertEqual((more, rows[0]["status"], rows[0]["reason"]), ([], "skipped", "http_budget"))

    def test_not_read_without_page_one_robots_or_without_html_pages(self):
        with patch("benefit_monitor.collectors.html.fetch") as fetch:
            self.assertEqual(html.collect_more([SOURCE], {}, []), ([], []))
            self.assertEqual(html.collect_more([dict(SOURCE, html_pages=1)], {"government": ROBOTS.decode()}, []), ([], []))
        fetch.assert_not_called()

    def test_robots_disallowing_page_two_is_a_failed_row(self):
        with patch("benefit_monitor.collectors.html.fetch") as fetch:
            more, rows = html.collect_more([SOURCE], {"government": "User-agent: *\nDisallow: /news/policyNewsList.do?pageIndex=\n"}, [])
        fetch.assert_not_called()
        self.assertEqual((more, rows[0]["status"]), ([], "failed"))

    def test_page_without_article_links_fails_but_no_matching_title_is_fine(self):
        with patch("benefit_monitor.collectors.html.fetch", return_value=b"<html>error</html>"):
            more, rows = html.collect_more([SOURCE], {"government": ROBOTS.decode()}, [])
        self.assertEqual((more, rows[0]["status"], rows[0]["candidates_count"]), ([], "failed", 0))
        with patch("benefit_monitor.collectors.html.fetch",
                   return_value=b'<a href="/news/policyNewsView.do?newsId=2">\xea\xb3\xb5\xea\xb3\xb5\xea\xb8\xb0\xea\xb4\x80 \xec\x9d\xb4\xec\xa0\x84</a>'):
            more, rows = html.collect_more([SOURCE], {"government": ROBOTS.decode()}, [])
        self.assertEqual((more, rows[0]["status"], rows[0]["candidates_count"]), ([], "checked", 0))

    def test_fetch_error_is_a_failed_row_not_an_exception(self):
        with patch("benefit_monitor.collectors.html.fetch", side_effect=TimeoutError("slow")):
            more, rows = html.collect_more([SOURCE], {"government": ROBOTS.decode()}, [])
        self.assertEqual((more, rows[0]["status"]), ([], "failed"))


class RunTests(unittest.TestCase):
    def test_run_reads_page_two_last_and_reports_it(self):
        from benefit_monitor.cli import run
        from benefit_monitor.store import save
        from test_pipeline import ROOT, NOW, SOURCE as TEST_SOURCE
        source = dict(TEST_SOURCE, id="government", html_url=SOURCE["html_url"], domains=SOURCE["domains"],
                      article_path_pattern=SOURCE["article_path_pattern"], keywords=SOURCE["keywords"],
                      html_pages=2, html_page_param="pageIndex")
        source.pop("feed_url", None)
        calls = []
        def fetch(url, domains):
            calls.append(url)
            return ROBOTS if url.endswith("robots.txt") else (PAGE2 if "pageIndex=2" in url else PAGE1).encode()
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            root = Path(directory)
            save(root / "sources.yaml", dict(sources=[source]))
            save(root / "input.json", [])
            with patch("benefit_monitor.collectors.html.fetch", side_effect=fetch):
                report = run(root, root / "input.json", online=True, now=NOW)
        self.assertEqual(calls, ["https://www.korea.kr/robots.txt", SOURCE["html_url"],
                                 "https://www.korea.kr/news/policyNewsList.do?pageIndex=2"])
        self.assertEqual([(r["source"], r["status"]) for r in report["html_extra_pages"]], [("government", "checked")])
        self.assertIn(KIMJANG, [e["url"] for e in report["new"] + report["needs_recheck"]])


class RegistryTests(unittest.TestCase):
    def test_html_pages_two_needs_page_parameter(self):
        root = Path(__file__).resolve().parents[1]
        schema = json.loads((root / "schema/source.schema.json").read_text(encoding="utf-8"))
        definition = json.loads((root / "sources/government.json").read_text(encoding="utf-8"))
        self.assertEqual(source_registry.validate(definition, schema, "government.json"), [])
        definition["collect"].pop("html_page_param")
        self.assertIn("government: html_pages 2 needs html_url and html_page_param",
                      source_registry.validate(definition, schema, "government.json"))
        definition["collect"]["html_pages"] = 3
        self.assertTrue(source_registry.validate(definition, schema, "government.json"))


if __name__ == "__main__":
    unittest.main()
