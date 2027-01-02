import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from benefit_monitor import collection_recovery as recovery, cost_policy
from test_exhibitions import NOW, show
from test_cloud_state import FixtureGitHub, FixtureCrypto
from benefit_monitor.cloud_state import GitHubStateStore

CONFIG = json.loads((Path(__file__).resolve().parents[1]/'sources.yaml').read_text())
TARGETS = CONFIG['collection_network']['timeout_groups']['public_sources']


def original():
    return dict(successful_sources=[s['id'] for s in CONFIG['sources'] if s['id'] not in TARGETS],
                failures=[dict(source=k, category='timeout') for k in TARGETS])


def temporary_checkout():
    folder = Path(__file__).resolve().parents[1]/'.tools/verification-tmp'
    folder.mkdir(parents=True, exist_ok=True)
    return tempfile.TemporaryDirectory(dir=folder)


class RecoveryTests(unittest.TestCase):
    def test_partial(self):
        snapshot = original()
        pages = [b'', '<a href="/news/policyNewsView.do?newsId=1">생활비 할인 혜택 안내</a>'.encode(),
                 '<a href="/briefing/pressReleaseView.do?newsId=2">온누리 할인 혜택 안내</a>'.encode(),
                 b'<a href="/briefing/pressReleaseView.do?newsId=3">other news</a>',
                 b'', b'<a href="/doc/ko/selectDoc.do?docSeq=1">other news</a>', b'',
                 json.dumps(dict(exhFlag='1', exhibitionsList=[show('1')])).encode(),
                 json.dumps(dict(exhFlag='1', exhibitionsList=[show('2','120','덕수궁')])).encode()]
        before = cost_policy.budget
        with patch('urllib.request.build_opener') as opener, patch.object(recovery.eshare_api, 'key', return_value=''):
            opener.return_value.open.side_effect = [io.BytesIO(page) for page in pages]
            result = recovery._collect(CONFIG, recovery.targets(CONFIG, snapshot), NOW, public=9, api=5)
        self.assertEqual(result['successful_sources'], TARGETS[:-1])
        self.assertEqual(result['held'], ['eshare'])
        self.assertEqual(result['public_used'], len(pages))
        self.assertEqual(len(result['incoming']), 4)
        self.assertTrue(all(i['needs_recheck'] for i in result['incoming']))
        self.assertEqual(snapshot, original())
        self.assertIs(cost_policy.budget, before)

    def test_permanent_errors_and_success_take_precedence(self):
        snapshot = original()
        for row, category in zip(snapshot['failures'], ['http_401','http_403','tls','parse_or_empty','http_503','http_503']):
            row['category'] = category
        self.assertEqual([s['id'] for s in recovery.targets(CONFIG, snapshot)], ['mmca'])
        snapshot['successful_sources'].append('mmca')
        self.assertFalse(recovery.targets(CONFIG, snapshot))

    def test_shared_robots_error_and_budget(self):
        selected = [s for s in recovery.targets(CONFIG, original()) if s['id'] in TARGETS[:3]]
        with patch('urllib.request.build_opener') as opener, patch.object(recovery.network, 'sleep'):
            opener.return_value.open.side_effect = TimeoutError()
            result = recovery._collect(CONFIG, selected, NOW, public=9, api=0)
        self.assertEqual(result['public_used'], 2)
        self.assertEqual(result['held'], ['mss_press','mafra_press'])
        self.assertFalse(result['successful_sources'])
        for count, category in [(1, 'request_budget'), (2, 'parse_or_empty')]:
            with patch('urllib.request.build_opener') as opener:
                opener.return_value.open.side_effect = [io.BytesIO(b''), io.BytesIO(b'broken')]
                result = recovery._collect(CONFIG, selected[:1], NOW, public=count, api=0)
            self.assertEqual(result['failures'][0]['category'], category)
            self.assertEqual(opener.return_value.open.call_count, count)

    def test_separate_limits(self):
        record = dict(public=89, api=4, reads=0)
        self.assertEqual(recovery.allowance(CONFIG, record, public_reserved=3), (3, 0))
        self.assertEqual(recovery.allowance(CONFIG, record, api_reserved=1, daily_used=72, read_reserved=25), (6, 2))
        self.assertEqual(recovery.allowance(CONFIG, record, api_reserved=1, daily_used=10, read_reserved=25), (6, 5))
        with self.assertRaises(ValueError):
            recovery.allowance(CONFIG, dict(record, public=None))
        selected = recovery.targets(CONFIG, original())
        with patch.object(recovery.eshare_api, 'key', return_value='fixture'), \
                patch.object(recovery.eshare_api, 'network_open', side_effect=TimeoutError()) as request:
            result = recovery._collect(CONFIG, selected, NOW, public=0, api=1)
        self.assertEqual((request.call_count, result['api_used'], result['public_used']), (1,1,0))
        self.assertEqual(result['held'], TARGETS[:-1])

    def test_atomic_claim_and_new_upload(self):
        with temporary_checkout() as tmp, patch.object(recovery, '_collect', return_value='ok') as collect:
            remote = FixtureGitHub()
            store = GitHubStateStore(tmp, 'test', FixtureCrypto(), opener=remote)
            origin = (42, 1)
            blob = store.write('collection', b'private candidate', None)
            snapshot = dict(original(), collected_at=NOW.isoformat())
            report = dict(verified_at=NOW.isoformat(), collection=dict(online=True),
                          cost_policy=dict(public_http_requests=6, eshare_listing_requests=2))
            record = recovery.metadata(CONFIG, snapshot, report, origin, NOW)
            recovery.record_upload(store, dict(record, blob=blob))
            self.assertNotIn(b'private candidate', remote.files['collection-recovery.json'])
            stale, lease = recovery.read_state(store._api)
            self.assertEqual(recovery.recover(store, CONFIG, NOW, origin, blob), 'ok')
            collect.assert_called_once()
            self.assertEqual(collect.call_args.kwargs, dict(public=89, api=0))
            with self.assertRaisesRegex(ValueError, 'http_409'):
                recovery._write(store, stale, lease)
            self.assertIsNone(recovery.recover(store, CONFIG, NOW, origin, blob))
            # All unreported requests stay charged across a new upload.
            blob = store.write('collection', b'next', blob)
            origin = (43, 1)
            recovery.record_upload(store, dict(record, blob=blob, origin=list(origin), public=81))
            self.assertIsNone(recovery.recover(store, CONFIG, NOW, origin, blob))
            self.assertEqual(collect.call_count, 1)

    def test_interrupted_worker(self):
        with temporary_checkout() as tmp, patch.object(recovery, '_collect') as collect:
            store = GitHubStateStore(tmp, 'test', FixtureCrypto(), opener=FixtureGitHub())
            origin = (42, 1)
            blob = store.write('collection', b'private', None)
            record = dict(day=NOW.date().isoformat(), blob=blob, origin=list(origin), config=recovery.version(CONFIG),
                          public=90, api=None, complete=False, retry=['government'])
            recovery.record_upload(store, record)
            collect.side_effect = RuntimeError('interrupted')
            with self.assertRaises(RuntimeError):
                recovery.recover(store, CONFIG, NOW, origin, blob)
            self.assertEqual(collect.call_args.kwargs['public'], 5)
            self.assertIsNone(recovery.recover(store, CONFIG, NOW, origin, blob))

    def test_upload_is_opt_in_and_keeps_candidates_private(self):
        from benefit_monitor import collection_snapshot as snap
        from benefit_monitor.store import save
        import os
        with temporary_checkout() as tmp:
            root = Path(tmp)
            remote = FixtureGitHub()
            store = GitHubStateStore(root, 'test', FixtureCrypto(), opener=remote)
            save(root/'sources.yaml', CONFIG)
            save(root/'report.json', dict(verified_at=NOW.isoformat(), collection=dict(online=True),
                                          cost_policy=dict(public_http_requests=86, eshare_listing_requests=1)))
            snap.capture(root, NOW, [dict(source='seoul', url='private candidate')], [], **original(), handoffs=[])
            with patch('benefit_monitor.cloud_state.GitHubStateStore', return_value=store), \
                    patch.object(snap, 'RecipientCrypto'), patch.dict(os.environ, GITHUB_RUN_ID='42',
                            GITHUB_RUN_ATTEMPT='1', BENEFIT_RECOVERY_SHADOW='false'):
                snap.upload(root, 'test', NOW)
                self.assertNotIn('collection-recovery.json', remote.files)
                os.environ['BENEFIT_RECOVERY_SHADOW'] = 'true'
                blob = snap.upload(root, 'test', NOW)
            state, _ = recovery.read_state(store._api)
            self.assertNotIn(b'private candidate', remote.files['collection-recovery.json'])
            self.assertEqual(recovery.decision(CONFIG, state, NOW, (42, 1), blob), ('recover_candidates', 9, 0))
