import base64
from datetime import date, datetime, timedelta
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from benefit_monitor import ai_usage, cloud_daily, model_comparison as mc
from benefit_monitor.trial_budget import TrialBudget
from benefit_monitor.ai_providers import HAIKU, LUNA

DAY = date(2027, 1, 1)
SNAPSHOT = 'a'*40


def kinds(usd=.10):
    return {'benefit':dict(requests=2, failed=0, usd=usd, web_searches=1, shown=True)}


def sample(offset, model=LUNA, usd=.10):
    return mc.sample((DAY+timedelta(days=offset)).isoformat(), model, kinds(usd))


class Store:
    def __init__(self):
        self.files = {ai_usage.FILE:json.dumps(ai_usage.add_day(None, '2026-12-31', kinds(.2)))}
        self.writes = []
        self.fail_report = False

    def _api(self, path, body=None):
        if path.startswith('actions/workflows/'):
            return {'workflow_runs':[]}
        name = path.removeprefix('contents/').split('?')[0]
        if body is None:
            if name not in self.files:
                raise ValueError('GitHub state request failed: http_404')
            return {'sha':'previous','content':base64.b64encode(self.files[name].encode()).decode()}
        if name == mc.REPORT and self.fail_report:
            raise ValueError('conflict')
        if name in self.files and body.get('sha') != 'previous':
            raise ValueError('missing sha')
        self.files[name] = base64.b64decode(body['content']).decode()
        self.writes.append(name)


class ComparisonTests(unittest.TestCase):
    def workspace(self):
        parent = Path(__file__).resolve().parents[1] / '.tools' / 'verification-tmp'
        parent.mkdir(parents=True, exist_ok=True)
        return tempfile.TemporaryDirectory(dir=parent)

    def test_migration_frozen_baseline_and_rolling_calendar(self):
        original = ai_usage.add_day(None,'2026-12-31',kinds(.2))
        original = ai_usage.add_day(original,'2027-01-01',kinds())
        rows = mc.history(original)
        self.assertEqual([r['model'] for r in rows],[HAIKU,LUNA])
        self.assertNotIn('checked',rows[0])
        self.assertEqual(mc.window(rows,LUNA,'2027-01-07',7)['daily'],.10)
        self.assertIsNone(mc.window(rows,LUNA,'2027-01-08',7)['daily'])
        for i in range(1,225):
            rows = mc.append(rows,sample(i),str(i))
        self.assertEqual(len(rows),211)
        self.assertEqual(rows[0]['day'],'2026-12-31')
        self.assertEqual(mc.window(rows,LUNA,rows[-1]['day'],90)['days'],90)
        self.assertIn('전환 225일차',mc.dashboard(rows))

    def test_complete_milestones_and_missing_dates(self):
        rows = [sample(i,HAIKU,.2) for i in range(-30,0)] + [sample(i) for i in range(30)]
        for count, expected in [(1,0),(7,1),(14,2),(30,3)]:
            self.assertEqual(mc.dashboard(rows[:30+count]).count('-50.0%'),expected)
        missing = mc.dashboard(rows[:31]+rows[32:])
        self.assertNotIn('-50.0%',missing)
        self.assertIn('관측 부족',missing)
        self.assertIn('29/30',missing)
        self.assertEqual(mc.stats(rows[30:31]*2)['days'],1)
        self.assertEqual(mc.stats(rows[30:31]*2)['daily'],.2)

    def test_rollback_comparison_starts_new_segment(self):
        rows = [sample(-1,HAIKU)] + [sample(i) for i in range(7)] + [sample(7,HAIKU)]
        text = mc.dashboard(rows)
        self.assertIn('gpt-6-luna → claude-haiku-5-5',text)
        self.assertIn('전환 1일차',text)
        self.assertIn('집계 중',text)

    def test_new_attempts_merge_same_day_without_recounting_replays(self):
        store = Store()
        def upload(run, model=LUNA):
            return ai_usage.upload(store,'2027-01-01',kinds(),None,None,None,
                                   model=model,run=run,measurements=None,snapshot=SNAPSHOT)
        store.fail_report = True
        self.assertEqual(upload('10.1'),'report_failed')
        store.fail_report = False
        self.assertEqual(upload('10.1'),'published')
        self.assertEqual(store.writes,[ai_usage.FILE,mc.REPORT])
        self.assertEqual(upload('11.1',HAIKU),'published')
        data = json.loads(store.files[ai_usage.FILE])
        self.assertEqual(len(data['days']),2)
        self.assertEqual(data['days'][-1]['total_requests'],4)
        self.assertEqual(data['days'][-1]['total_usd'],.2)
        self.assertEqual(len(data['model_runs']),3)
        self.assertEqual(mc.window(data['model_runs'],LUNA,'2027-01-01',7)['requests'],2)

    def test_damaged_usage_is_not_reset(self):
        for raw in ['{', '{}', None]:
            store = Store()
            if raw is None:
                store.files.clear()
            else:
                store.files[ai_usage.FILE] = raw
            self.assertEqual(ai_usage.upload(store,'2027-01-01',kinds(),None,None,None,
                             model=LUNA,run='1',measurements=None),'usage_failed')
            self.assertFalse(store.writes)

    def test_deployment_needs_exact_commit_and_verification(self):
        for sha, result, expected in [('b'*40,'success',None),(SNAPSHOT,'success',True),
                                      (SNAPSHOT,'failure',False),(SNAPSHOT,'skipped',None)]:
            def get(path):
                if path.startswith('actions/workflows'):
                    return dict(workflow_runs=[dict(display_title='승인 스냅샷 게시 '+sha,
                                                    status='completed',conclusion='success',id=9)])
                self.assertEqual(path,'actions/runs/9/jobs')
                return dict(jobs=[dict(name='deploy-cloudflare',steps=[
                    dict(name='Verify the release served by ktslab.xyz',conclusion=result)])])
            row = dict(snapshot=SNAPSHOT)
            with patch.object(Store,'_api',side_effect=get):
                ai_usage.reconcile_deployments(Store(),[row])
            self.assertIs(row.get('deployed'),expected)

    def test_only_aggregate_validated_drafts_with_measured_latency(self):
        with self.workspace() as tmp:
            rows = []
            for i in range(3):
                folder = Path(tmp)/str(i)
                folder.mkdir()
                rows.append(dict(id=str(i),status='completed',charged_microdollars=1000))
                if i == 2:
                    continue
                (folder/'metadata.json').write_text(json.dumps({'response_ms':1000+200*i,'prompt':'PRIVATE'}))
                verdict = dict(valid=i==0,errors=[] if not i else ['summary_number','picks_duplicate','PRIVATE'])
                (folder/'validation.json').write_text(json.dumps(verdict))
            metrics = mc.metrics(rows,tmp)
        self.assertEqual((metrics['checked'],metrics['valid'],metrics['check_cost']),(2,1,2000))
        self.assertEqual((metrics['duplicates'],metrics['numbers']),(1,1))
        review = dict(status='completed',findings=[dict(issue='date_mismatch',quote='PRIVATE')])
        row = mc.sample('2027-01-01',LUNA,kinds(),review,metrics)
        text = mc.dashboard([row])
        self.assertIn('1.10초',text)
        self.assertIn('$0.002000',text)
        self.assertIn('1/2 (50.0%)',text)
        self.assertEqual(row['date_flags'],1)
        self.assertNotIn('PRIVATE',json.dumps(row)+text)

    def test_cloud_review_exports_only_new_ledger_rows_and_links_report(self):
        store = Store()
        with self.workspace() as tmp:
            root = Path(tmp)
            budget = TrialBudget.initialize(root/cloud_daily.BUDGET,HAIKU,'0.10','0.50')
            for i in (1,2):
                rid = str(i)*64
                budget.reserve(rid,2000,model=HAIKU if i==1 else LUNA)
                budget.settle(rid,1000,{},'b'*64)
            run = root/'.tools/claude-trial/live/runs'/rid
            run.mkdir(parents=True)
            (run/'metadata.json').write_text(json.dumps(dict(kind='benefit',response_ms=300)))
            (run/'validation.json').write_text(json.dumps(dict(valid=True)))
            with patch.dict(os.environ, BENEFIT_AI_MODEL=LUNA,GITHUB_RUN_ID='123',
                            GITHUB_STEP_SUMMARY=str(root/'summary.md')), \
                    patch('benefit_monitor.ops_review.refresh_from_delivery',return_value={}), \
                    patch('benefit_monitor.gate_corpus.daily',return_value=None), \
                    patch('benefit_monitor.discovery_search.funnel',return_value=None), \
                    patch.object(cloud_daily,'runtime_report',return_value=None):
                result = cloud_daily.day_review(root,store,datetime.fromisoformat('2027-01-01T04:00:00+09:00'),
                                                1,{'benefit':True},SNAPSHOT)
            self.assertEqual(result['comparison_status'],'published')
            self.assertIn(mc.REPORT,(root/'summary.md').read_text())
            row = json.loads(store.files[ai_usage.FILE])['model_runs'][-1]
            self.assertEqual((row['model'],row['requests'],row['elapsed'],row['valid'],row['shown']),
                             (LUNA,1,300,1,1))
            self.assertNotIn(rid,store.files[ai_usage.FILE])
