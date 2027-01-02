"""Free collection snapshot reused by the AI run; no network, no age binary."""
import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from benefit_monitor import cli, collection_snapshot as snap
from benefit_monitor.store import save, load
from test_pipeline import benefit, SOURCE, NOW


def temporary_checkout():
    folder = Path(__file__).resolve().parents[1]/'.tools/verification-tmp'
    folder.mkdir(parents=True, exist_ok=True)
    return tempfile.TemporaryDirectory(dir=folder)


class CollectionSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.temp = temporary_checkout(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        save(self.root/'sources.yaml', dict(sources=[dict(SOURCE, feed_url='https://official.example/feed')], max_age_days=7))
        self.item = benefit(); save(self.root/'inputs/items.json', [self.item.data()])
        self.candidate = dict(source='test', url='https://official.example/new', title='New notice', summary='candidate', needs_recheck=True)

    def collect_online(self):
        with patch('benefit_monitor.cli.collect', return_value=[self.candidate]):
            return cli.run(self.root, self.root/'inputs/items.json', True, NOW)

    def test_online_collection_records_snapshot(self):
        self.collect_online()
        data = load(self.root/snap.SNAPSHOT, None)
        self.assertEqual(data['schema_version'], 1)
        self.assertEqual(data['collected_at'], NOW.isoformat())
        self.assertEqual([c['url'] for c in data['incoming']], [self.candidate['url']])
        self.assertEqual(data['successful_sources'], ['test'])

    def test_run_with_snapshot_makes_no_listing_request_and_keeps_results(self):
        first = self.collect_online()
        data = load(self.root/snap.SNAPSHOT, None)
        with patch('benefit_monitor.cli.collect', side_effect=AssertionError('no listing fetch')):
            again = cli.run(self.root, self.root/'inputs/items.json', True, NOW + timedelta(hours=1), snapshot=data)
        self.assertEqual(again['cost_policy']['public_http_requests'], 0)
        self.assertEqual(again['collection']['successful_sources'], first['collection']['successful_sources'])
        self.assertEqual([r['id'] for r in again['review_queue']], [r['id'] for r in first['review_queue']])

    def test_replay_uses_recovery_time_without_overwriting_a_newer_failure(self):
        self.collect_online()
        data = load(self.root/snap.SNAPSHOT, None)
        stamp = (NOW + timedelta(minutes=10)).isoformat()
        data['recovered_at'] = {'test': stamp}
        path = self.root/'cache/operational_state.json'
        with patch('benefit_monitor.cli.collect', side_effect=AssertionError('no listing fetch')):
            cli.run(self.root, online=True, now=NOW + timedelta(hours=1), snapshot=data)
            state = load(path, None)
            row = state['sources']['test']
            self.assertEqual(row['last_success_at'], stamp)
            row.update(last_attempt_at=(NOW+timedelta(minutes=20)).isoformat(), consecutive_failures=1)
            save(path, state)
            cli.run(self.root, online=True, now=NOW + timedelta(hours=2), snapshot=data)
            self.assertEqual(load(path, None)['sources']['test'], row)

    def test_only_todays_well_formed_snapshot_is_used(self):
        self.collect_online()
        raw = (self.root/snap.SNAPSHOT).read_bytes()
        self.assertIsNotNone(snap.parse_today(raw, NOW + timedelta(hours=2)))
        self.assertIsNone(snap.parse_today(raw, NOW + timedelta(days=1)))   # yesterday's collection
        self.assertIsNone(snap.parse_today(raw, NOW - timedelta(hours=1)))  # from the future
        bad = json.loads(raw); bad['incoming'] = 'x'
        self.assertIsNone(snap.parse_today(json.dumps(bad).encode(), NOW))
        self.assertIsNone(snap.parse_today(b'not json', NOW))

    def test_recipient_file_is_a_public_age_key(self):
        root = Path(__file__).resolve().parents[1]
        self.assertRegex(snap.recipient(root), r'^age1[a-z0-9]{20,200}$')


class RecoveryMergeTests(unittest.TestCase):
    def setUp(self):
        from test_collection_recovery import CONFIG, original
        from benefit_monitor import collection_recovery as recovery
        self.config = CONFIG
        self.blob = 'a'*40
        self.now = NOW + timedelta(hours=1)
        self.row = dict(source='government', url='https://www.korea.kr/news/policyNewsView.do?newsId=1',
                        title='혜택 안내', summary='확인 전', needs_recheck=True)
        self.base = dict(original(), schema_version=1, collected_at=NOW.isoformat(),
                         incoming=[dict(source='seoul',url='original'), dict(self.row, url='old')],
                         handoffs=[dict(source='government'),dict(source='eshare')], district_coverage=[dict(mode='cached')],
                         festivals={'original':True}, groceries={'partial':True})
        self.record = dict(origin=[12,1], blob=self.blob, day=NOW.date().isoformat(),
                           config=recovery.version(CONFIG), public=80, api=None, complete=False,
                           retry=[s['id'] for s in recovery.targets(CONFIG, self.base)])
        self.claim = dict(origin=[12,1], public=15, api=0, producer=[34,1], code='d'*40)
        self.delta = dict(schema_version=1, blob=self.blob, config=self.record['config'], origin=[12,1],
                          producer=[34,1], code='d'*40, recovered_at=self.now.isoformat(),
                          successful_sources=['government','mafra_press'], incoming=[self.row, self.row],
                          failures=[dict(source='mss_press', category='timeout')],
                          held=['eshare','mmca','mof_press'], public_used=5, api_used=0)

    def test_replace_only_successes(self):
        from benefit_monitor.collection_merge import combine
        before = json.dumps(self.base)
        result = combine(self.base,self.delta,self.record,self.claim,self.config,self.now)
        self.assertEqual(json.dumps(self.base), before)
        self.assertEqual(result['incoming'], [self.base['incoming'][0],self.row])
        self.assertEqual(result['handoffs'], [dict(source='eshare')])
        self.assertEqual(result['failures'], [f for f in self.base['failures'] if f['source'] not in self.delta['successful_sources']])
        for key in ('groceries','festivals','district_coverage','collected_at'):
            self.assertEqual(result[key], self.base[key])
        self.assertEqual(result['recovered_at'], dict.fromkeys(self.delta['successful_sources'],self.now.isoformat()))

    def test_reject_whole_delta(self):
        from benefit_monitor.collection_merge import combine
        for change in [dict(blob='c'*40), dict(origin=[12,2]), dict(schema_version=2),
                       dict(recovered_at=(NOW-timedelta(days=1)).isoformat()),
                       dict(recovered_at=(self.now+timedelta(seconds=1)).isoformat()),
                       dict(incoming=[dict(self.row, source='seoul')]), dict(incoming=[dict(self.row, verified_at=NOW.isoformat())]),
                       dict(incoming=[dict(self.row,url='https://example.org/')]), dict(public_used=16),
                       dict(api_used=True), dict(successful_sources=['government','eshare'])]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                combine(self.base,dict(self.delta, **change),self.record,self.claim,self.config,self.now)

    def prepare_store(self, crypto, writer):
        from benefit_monitor import collection_merge as merge, collection_recovery as recovery
        from benefit_monitor.cloud_state import GitHubStateStore, REPOSITORY
        from test_cloud_state import FixtureGitHub, blob_sha
        tmp = temporary_checkout()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        save(root/'sources.yaml', self.config)
        remote = FixtureGitHub()
        reader = GitHubStateStore(root, 'fixture', crypto, opener=remote)
        free = GitHubStateStore(root, 'fixture', writer, opener=remote)
        self.blob = free.write('collection', merge.encode(self.base), None)
        self.record['blob'] = self.blob
        recovery.record_upload(free, self.record)
        result = {k:self.delta[k] for k in ('successful_sources','held','failures','incoming','public_used','api_used')}
        with patch.object(recovery, '_collect', return_value=result):
            sha = merge.upload_recovery(free,self.config,self.now,[12,1],self.blob,[34,1],'d'*40)
        self.assertTrue(sha)
        remote.files['briefing.json'] = b'public'
        self.public = blob_sha(b'public')
        self.proof = dict(name=f'Recovery {self.blob} {sha}', conclusion='success')
        original = reader._api

        def github(path, *args, **kwargs):
            if path == 'actions/runs/34/attempts/1':
                return dict(id=34,run_attempt=1,event='workflow_dispatch',path='.github/workflows/collection-recovery.yml',
                            head_branch='main',head_repository=dict(full_name=REPOSITORY),head_sha='d'*40,
                            conclusion='success',run_started_at=NOW.isoformat())
            if path == 'actions/runs/34/attempts/1/jobs':
                return dict(jobs=[self.proof])
            return original(path,*args,**kwargs)
        reader._api = github
        return reader, remote

    def test_replay_conflict_and_tampering(self):
        import os
        from benefit_monitor import collection_merge as merge
        from test_cloud_state import FixtureCrypto
        store, remote = self.prepare_store(FixtureCrypto(), FixtureCrypto())
        original = dict(remote.files)
        with self.assertRaises(ValueError):
            merge.merge(store,self.config,self.now,'e'*40)
        with patch.dict(self.proof, conclusion='failure'), self.assertRaises(ValueError):
            merge.merge(store,self.config,self.now,self.public)
        self.assertEqual(remote.files, original)
        with patch('benefit_monitor.collection_recovery._write', side_effect=ValueError('conflict')), self.assertRaises(ValueError):
            merge.merge(store,self.config,self.now,self.public)
        with patch.dict(os.environ, BENEFIT_USE_MERGED_COLLECTION='true'):
            self.assertEqual(snap.restore(store,self.now), self.base)
            self.assertEqual(merge.merge(store,self.config,self.now,self.public)['status'], 'collection_merged')
            saved = dict(remote.files)
            self.assertEqual(merge.merge(store,self.config,self.now,self.public)['status'], 'already_merged')
            self.assertEqual(remote.files, saved)
            self.assertEqual(remote.files['ai-collection.age'], original['ai-collection.age'])
            self.assertIn('recovered_at', snap.restore(store,self.now))
            remote.files[f'ai-collection-recovery-{self.blob}.age'] = b'corrupt'
            with self.assertRaises(ValueError):
                merge.merge(store,self.config,self.now,self.public)
            self.assertEqual(snap.restore(store,self.now), self.base)

    def test_real_age_encrypted_roundtrip(self):
        import subprocess
        from scripts.install_age import verify_installation
        from benefit_monitor.age_state import AgeState
        from benefit_monitor import collection_merge as merge
        project = Path(__file__).resolve().parents[1]
        binary = verify_installation(project)
        if not binary:
            self.skipTest('project age not installed')
        with temporary_checkout() as tmp:
            root = Path(tmp)
            identity = root/'fixture-key'
            subprocess.run([binary.with_name('age-keygen'), '-o', identity], capture_output=True, check=True)
            with patch('benefit_monitor.age_state.verify_installation', return_value=binary), \
                    patch('scripts.install_age.verify_installation', return_value=binary):
                crypto = AgeState(root, identity)
                (root/'public').mkdir()
                (root/snap.RECIPIENT).write_text(crypto.recipient)
                writer = snap.RecipientCrypto(root)
                store, remote = self.prepare_store(crypto, writer)
                with self.assertRaises(ValueError):
                    writer.decrypt(remote.files['ai-collection.age'])
                self.assertEqual(merge.merge(store,self.config,self.now,self.public)['recovered'], 2)
                for name, body in remote.files.items():
                    if name.endswith('.age'):
                        self.assertTrue(body.startswith(b'age-encryption.org/v1'))
                    self.assertNotIn(b'policyNewsView', body)
                    self.assertNotIn(b'AGE-SECRET-KEY', body)


if __name__ == '__main__':
    unittest.main()
