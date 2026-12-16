import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from scripts.assemble_pages import assemble
from scripts import cloudflare_release

ROOT = Path(__file__).resolve().parents[1]


class FrontendDeliveryTests(unittest.TestCase):
    def test_screen_keeps_validity_and_content_without_operating_history(self):
        expected = dict(status='partial', source_health={'seoul': {}}, items=[{'title': '혜택'}],
                        valid_through='2026-12-14', subscriptions={'items': []}, withheld={'pending': 23})
        original = dict(expected, operational_state={'items': {}}, review_queue=[{'id': 'abc'}])
        self.assertEqual(json.loads(cloudflare_release.screen_bytes(json.dumps(original))), expected)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / 'frontend/dist/assets').mkdir(parents=True)
        (self.root / 'delivery/public').mkdir(parents=True)
        (self.root / 'frontend/dist/index.html').write_text('<html lang="ko">app</html>')
        (self.root / 'frontend/dist/assets/app.js').write_text('export{}')
        for name, content in [('briefing.json', '{"status":"collection_failed","items":[]}\n'), ('briefing.md', '# Public\n')]:
            (self.root / 'delivery/public' / name).write_text(content)
        (self.root / 'delivery/public/index.html').write_text('legacy')

    def test_assembles_exact_public_bytes_and_only_app_assets(self):
        out = assemble(self.root)
        for name in ['briefing.json', 'briefing.md']:
            self.assertEqual((out / name).read_bytes(), (self.root / 'delivery/public' / name).read_bytes())
        self.assertEqual((out / 'index.html').read_text(), '<html lang="ko">app</html>')
        self.assertTrue((out / 'assets/app.js').exists())
        self.assertEqual({p.name for p in (self.root / 'delivery/public').iterdir()}, {'index.html', 'briefing.json', 'briefing.md'})
        (out / 'assets/obsolete.js').write_text('old')
        assemble(self.root)
        self.assertFalse((out / 'assets/obsolete.js').exists())

    def test_admin_page_is_staged_but_other_html_is_not(self):
        (self.root / 'frontend/dist/admin.html').write_text('<html lang="ko">admin</html>')
        out = assemble(self.root)
        self.assertEqual((out / 'admin.html').read_text(), '<html lang="ko">admin</html>')
        (self.root / 'frontend/dist/other.html').write_text('x')
        with self.assertRaises(ValueError):
            assemble(self.root)

    def test_private_and_unexpected_build_files_are_rejected_before_replacement(self):
        out = assemble(self.root)
        (self.root / 'frontend/dist/report.json').write_text('private')
        with self.assertRaises(ValueError):
            assemble(self.root)
        self.assertTrue((out / 'index.html').exists())
        self.assertFalse((out / 'report.json').exists())

    def test_symlink_build_files_are_rejected(self):
        (self.root / 'frontend/dist/assets/leak.js').symlink_to(self.root / 'delivery/public/briefing.json')
        with self.assertRaises(ValueError):
            assemble(self.root)

    def test_cloudflare_stages_only_public_files_under_the_benefit_path(self):
        build = self.root / 'delivery/cloudflare-dist'
        (build / 'assets').mkdir(parents=True)
        (build / 'index.html').write_text(
            '<html><head><script type="module" src="/benefit-monitor/assets/app.js"></script></head>'
            '<body><div id="app"></div></body></html>'
        )
        (build / 'assets/app.js').write_text('export{}')
        (self.root / 'frontend/dist/admin.html').write_text('admin')
        with patch.object(cloudflare_release, 'blob_sha', side_effect=['a' * 40, 'a' * 40, None]):
            release = cloudflare_release.prepare(
                self.root, 'owner/repo', 'b' * 40, 42, None, snapshot='c' * 40
            )
        target = self.root / 'delivery/cloudflare'
        page = target / 'benefit-monitor'
        self.assertEqual({p.name for p in page.iterdir()},
                         {'assets', 'index.html', '404.html', 'briefing.json', 'briefing.md', 'screen.json', 'release.json', 'manifest.webmanifest', 'preview.png', 'icon-192.png', 'icon-512.png'})
        unavailable = (page / '404.html').read_text()
        self.assertIn('noindex,nofollow', unavailable)
        self.assertIn('href="/benefit-monitor/#subscriptions"', unavailable)
        self.assertNotIn('og:title', unavailable)
        config = json.loads((ROOT / 'deployment/cloudflare/wrangler.jsonc').read_text())
        self.assertEqual(config['assets']['not_found_handling'], '404-page')
        self.assertEqual(json.loads((page / 'release.json').read_text()), release)
        self.assertEqual(release['html']['assets'], ['/benefit-monitor/assets/app.js'])
        self.assertIn(f'content="{release["html"]["marker"]}"', (page / 'index.html').read_text())
        self.assertNotIn('index.html', release['files'])
        self.assertEqual(release['files']['screen.json'], hashlib.sha256((page / 'screen.json').read_bytes()).hexdigest())
        self.assertIn('/benefit-monitor/screen.json\n  Cache-Control: no-store', (target / '_headers').read_text())
        self.assertIn('Cache-Control: no-store', (target / '_headers').read_text())
        (build / 'admin.html').write_text('admin')
        with self.assertRaises(ValueError):
            assemble(self.root, cloudflare=True)

    def test_cloudflare_blocks_changed_source_or_withdrawals(self):
        with patch.object(cloudflare_release, 'blob_sha', return_value='new'):
            with self.assertRaisesRegex(ValueError, 'newer briefing'):
                cloudflare_release.check_source('owner/repo', 'old', None)
        with patch.object(cloudflare_release, 'blob_sha', side_effect=['same', 'new']):
            with self.assertRaisesRegex(ValueError, 'withdrawal list changed'):
                cloudflare_release.check_source('owner/repo', 'same', 'old')

    def test_cloudflare_blocks_an_older_workflow_even_if_the_source_matches(self):
        with patch.object(cloudflare_release, 'fetch', return_value=b'{"run_number": 42}'):
            with self.assertRaisesRegex(ValueError, 'already deployed'):
                cloudflare_release.check_deployed({'run_number': 41})
            with self.assertRaisesRegex(ValueError, 'already deployed'):
                cloudflare_release.check_deployed({'run_number': 42})
            cloudflare_release.check_deployed({'run_number': 43})

    def test_cloudflare_verifies_rewritten_html_and_exact_data(self):
        asset = '/benefit-monitor/assets/app.js'
        briefing = b'{"items": []}\n'
        release = {
            'run_number': 42,
            'html': {'marker': 'current', 'assets': [asset]},
            'files': {'briefing.json': hashlib.sha256(briefing).hexdigest()},
        }
        rewritten = (
            f"<meta content='current' name='benefit-monitor-release'>"
            f"<script src='{asset}' type='module'></script>"
            "<div id='app'></div><script src='https://example.com/beacon.js'></script>"
        ).encode()
        responses = {'release.json': json.dumps(release).encode(), '': rewritten, 'briefing.json': briefing}
        with patch.object(cloudflare_release, 'fetch', side_effect=responses.__getitem__):
            cloudflare_release.check_deployed(release, verify=True)
            for wrong_html in (rewritten.replace(b'current', b'old'),
                               rewritten.replace(b'app.js', b'old.js'),
                               rewritten.replace(b"id='app'", b"id='missing'")):
                with self.subTest(html=wrong_html), self.assertRaisesRegex(ValueError, 'index.html'):
                    responses[''] = wrong_html
                    cloudflare_release.check_deployed(release, verify=True)
            responses[''] = rewritten
            responses['briefing.json'] = briefing.strip()
            with self.assertRaisesRegex(ValueError, 'briefing.json'):
                cloudflare_release.check_deployed(release, verify=True)

    def test_cloudflare_verify_waits_for_older_release_and_mixed_files(self):
        release = {'run_number': 42, 'html': {'marker': 'current', 'assets': []}, 'files': {}}
        current = json.dumps(release).encode()
        unavailable = HTTPError('https://example.com/release.json', 404, 'Not Found', None, None)
        stale = b'<meta name="benefit-monitor-release" content="old"><div id="app"></div>'
        ready = stale.replace(b'"old"', b'"current"')
        responses = [unavailable, b'{"run_number": 41}', current, stale, current, ready]
        with patch.object(cloudflare_release, 'fetch', side_effect=responses) as fetch, \
                patch.object(cloudflare_release.time, 'sleep') as sleep:
            cloudflare_release.verify_public_release(release)
        self.assertEqual(fetch.call_count, 6)
        self.assertEqual(sleep.call_count, 3)

    def test_cloudflare_verify_does_not_retry_conflicts_or_forbidden_requests(self):
        release = {'run_number': 42, 'source': 'expected'}
        for current in (b'{"run_number": 43}', b'{"run_number": 42, "source": "different"}'):
            with self.subTest(current=current), patch.object(cloudflare_release, 'fetch', return_value=current) as fetch:
                with self.assertRaisesRegex(ValueError, 'conflicting or newer release'):
                    cloudflare_release.verify_public_release(release)
                fetch.assert_called_once_with('release.json')
        forbidden = HTTPError('https://example.com/release.json', 403, 'Forbidden', None, None)
        with patch.object(cloudflare_release, 'fetch', side_effect=forbidden) as fetch:
            with self.assertRaises(HTTPError):
                cloudflare_release.verify_public_release(release)
            fetch.assert_called_once_with('release.json')

    def test_cloudflare_verify_times_out_with_both_release_numbers(self):
        with patch.object(cloudflare_release, 'fetch', return_value=b'{"run_number": 41}'), \
                patch.object(cloudflare_release.time, 'monotonic', side_effect=[0, 120]):
            with self.assertRaisesRegex(ValueError, 'timed out.*expected run 42, observed run 41'):
                cloudflare_release.verify_public_release({'run_number': 42})

    def test_cloudflare_fetch_sends_its_own_user_agent(self):
        # ktslab.xyz Browser Integrity Check answers the default Python-urllib agent with 403 (1010).
        class Response:
            url = cloudflare_release.SITE + 'screen.json'
            headers = {'Cache-Control': 'no-store'}
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, limit): return b'{}'
        with patch.object(cloudflare_release, 'urlopen', return_value=Response()) as urlopen:
            self.assertEqual(cloudflare_release.fetch('screen.json'), b'{}')
        agent = urlopen.call_args.args[0].get_header('User-agent')
        self.assertTrue(agent and not agent.startswith('Python-urllib'), agent)

    def test_checked_in_source_policy_matches_collector_allowlists(self):
        policy=json.loads((ROOT/'frontend/src/source-policy.json').read_text())
        config=json.loads((ROOT/'sources.yaml').read_text())
        self.assertEqual(policy['maxAgeDays'],config['max_age_days'])
        self.assertEqual(policy['sources'],{s['id']:{'name':s.get('name',s['id']),'domains':s['domains']} for s in config['sources']})
        self.assertEqual(policy['districts'],[d['name'] for d in json.loads((ROOT/'districts.json').read_text())['districts']])

class GrowthPageTests(unittest.TestCase):
    def test_share_routes_match_frontend_and_escape_labels(self):
        from scripts.growth_pages import write_entries
        data = dict(status='partial',
                    items=[dict(source='seoul', url='https://mediahub.seoul.go.kr/archives/1', title='"><script>')],
                    subscriptions={'items': [dict(id='2026000497', name='서울 가'), dict(id='../oops', name='서울 나')]})
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            write_entries(root, data)
            benefit = (root / 'benefits/1f2cbffcf18cb21a/index.html').read_text()
            self.assertIn('#benefits/1f2cbffcf18cb21a', benefit)
            self.assertIn('noindex,nofollow', benefit)
            self.assertNotIn('<script>', benefit)
            self.assertIn('#subscriptions/2026000497', (root / 'subscriptions/2026000497/index.html').read_text())
            self.assertEqual(len(list(root.rglob('index.html'))), 2)

    def test_failed_release_has_no_share_pages(self):
        from scripts.growth_pages import entries
        self.assertEqual(list(entries({'status': 'collection_failed', 'items': [{}]})), [])

    def test_only_current_reviewed_benefits_can_be_indexed(self):
        from datetime import datetime, timedelta, timezone
        from scripts.growth_pages import enable_search, write_entries, benefit_id
        now = datetime.now(timezone.utc).replace(microsecond=0)
        start = (now - timedelta(minutes=5)).isoformat()
        end = (now + timedelta(hours=3)).isoformat()
        item = dict(source='seoul', url='https://mediahub.seoul.go.kr/archives/1', title='<공개> & 안내',
                    summary='공개용 요약', conditions='자격 확인', verified_at=start, display_until=end,
                    fee_status='unknown', validity_kind='ongoing', districts=[], needs_recheck=False,
                    review={'kind': 'human'})
        shell = (ROOT / 'frontend/index.html').read_text()
        data = dict(schema_version=1, generated_at=start, source_report_at=start, valid_through=end,
                    status='partial', items=[item])
        with tempfile.TemporaryDirectory() as temp:
            page = Path(temp)
            write_entries(page, data)
            home = enable_search(page, data, shell)
            key = benefit_id(item['source'], item['url'])
            self.assertIn(f'/benefit-monitor/benefits/{key}/', home)
            detail = (page / 'benefits' / key / 'index.html').read_text()
            self.assertIn(f'https://ktslab.xyz/benefit-monitor/benefits/{key}/', detail)
            self.assertIn('index,follow,unavailable_after:', detail)
            self.assertIn('&lt;공개&gt; &amp; 안내', detail)
            self.assertIn('비용 미확인', detail)
            self.assertNotIn('http-equiv="refresh"', detail)
            for change in (dict(needs_recheck=True), dict(review=None), dict(review={'kind': 'ai_auto'}),
                           dict(display_until=start), dict(url='https://example.com/')):
                invalid = dict(data, items=[dict(item, **change)])
                self.assertEqual(enable_search(page, invalid, shell), shell)
            self.assertEqual(enable_search(page, dict(data, valid_through=start), shell), shell)
