"""Cloud admission checks must stop before collection or provider requests."""
import hashlib
import importlib
import json
import os
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
import unittest

import test_cloud_state as state_fixture
from benefit_monitor.store import load

KEY='fixture-anthropic-key-123456'
ENV={'BENEFIT_AI_CLOUD':'1','GITHUB_ACTIONS':'true','GITHUB_REPOSITORY':'Kim-Taesu/benefit-monitor',
     'GITHUB_EVENT_NAME':'workflow_dispatch','GITHUB_REF':'refs/heads/main','ANTHROPIC_API_KEY':KEY,'GH_TOKEN':'fixture-token','GITHUB_SHA':'a'*40}
NOW=datetime.fromisoformat('2026-11-06T06:05:00+09:00')

class CloudDailyTests(unittest.TestCase):
    def setUp(self):
        self.fixture=state_fixture.CloudStateTests();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.root=self.fixture.root
        self.fixture.control['api_key_sha256']=hashlib.sha256(KEY.encode()).hexdigest()
        self.fixture.session()
        self.public_restore=patch('benefit_monitor.cloud_daily.restore_public')
        self.public_restore.start();self.addCleanup(self.public_restore.stop)
        self.env=patch.dict(os.environ,ENV,clear=True);self.env.start();self.addCleanup(self.env.stop)

    def module(self):
        try:return importlib.import_module('benefit_monitor.cloud_daily')
        except ModuleNotFoundError:self.fail('cloud 일일 제어가 아직 구현되지 않음')

    def test_manual_refresh_preserves_ledger_and_previous_outcome_and_runs_once(self):
        m=self.module();store=self.fixture.store()
        before=json.loads(store.read('control')[0])
        before['days'][NOW.date().isoformat()]={'status':'completed','marker':'original'}
        _,sha=store.read('control');store.write('control',json.dumps(before).encode(),sha)
        with patch.object(m,'todays_refresh',return_value='ready'),patch.object(m,'daily',return_value={'status':'completed'}) as run,patch.object(m.collection_snapshot,'restore',return_value=None),patch.object(m,'publish_snapshot',return_value={'status':'dispatched_not_yet_verified'}):
            result=m.cloud_run(self.root,now=NOW,check_only=False,store=store,refresh_completed=True)
            self.assertEqual(result['status'],'completed');run.assert_called_once()
            after=json.loads(store.read('control')[0])
            self.assertEqual(after['budget'],before['budget'])
            self.assertEqual(after['days'][NOW.date().isoformat()]['manual_refresh_of'],before['days'][NOW.date().isoformat()])
            with self.assertRaisesRegex(ValueError,'already refreshed'):
                m.cloud_run(self.root,now=NOW,check_only=False,store=store,refresh_completed=True)
            self.assertEqual(run.call_count,1)

    def test_recovery_keeps_refresh_marker_and_original_completion(self):
        from benefit_monitor.cloud_state import CloudSession
        store=self.fixture.store();session=CloudSession.restore(self.root,store)
        day=NOW.date().isoformat()
        session.mark_day(day);session.finish(day,'completed')
        session.refresh_completed_day(day,NOW)
        session.close_unresolved(day,NOW);session.finish(day,'completed')
        row=session.control['days'][day]
        self.assertEqual(row['manual_refresh_of']['status'],'completed')
        with self.assertRaisesRegex(ValueError,'already refreshed'):session.refresh_completed_day(day,NOW)

    def test_manual_refresh_requires_dispatch_and_no_recovery_flags(self):
        m=self.module()
        with patch.object(m,'daily',side_effect=AssertionError('no spend')):
            for flag in ('check_only','resume','retry','probe_only','close_unresolved'):
                kwargs={'check_only':False,flag:True}
                with self.subTest(flag=flag),self.assertRaisesRegex(ValueError,'without recovery'):
                    m.cloud_run(self.root,now=NOW,store=self.fixture.store(),refresh_completed=True,**kwargs)
            for event in ('schedule','workflow_run'):
                with patch.dict(os.environ,{'GITHUB_EVENT_NAME':event}),self.assertRaisesRegex(ValueError,'manual dispatch'):
                    m.cloud_run(self.root,now=NOW,check_only=False,store=self.fixture.store(),refresh_completed=True)
            with patch.object(m,'todays_refresh',return_value='ready'),self.assertRaisesRegex(ValueError,'completed day'):
                m.cloud_run(self.root,now=NOW,check_only=False,store=self.fixture.store(),refresh_completed=True)

    def test_cloud_key_is_explicit_and_trusted(self):
        from benefit_monitor import claude_trial
        self.assertTrue(hasattr(claude_trial,'configured_key'),'명시적 cloud key loader 필요')
        self.assertEqual(claude_trial.configured_key(self.root),KEY)
        for field,value in [('GITHUB_EVENT_NAME','pull_request'),('GITHUB_REPOSITORY','other/repo'),('GITHUB_ACTIONS','false'),('ANTHROPIC_API_KEY','')]:
            with self.subTest(field=field),patch.dict(os.environ,{field:value}):
                with self.assertRaises(ValueError):claude_trial.configured_key(self.root)
        with patch.dict(os.environ,{'BENEFIT_AI_CLOUD':'0'}),patch.object(claude_trial,'load_key',return_value='local-key') as local:
            self.assertEqual(claude_trial.configured_key(self.root),'local-key');local.assert_called_once_with(self.root/'.env.claude','ANTHROPIC_API_KEY')

    def test_private_merge_skips_completed_day_and_provider(self):
        m = self.module()
        completed = datetime.fromisoformat('2026-11-05T22:00:00+09:00')
        store = self.fixture.store()
        before = dict(self.fixture.remote.files)
        with patch.object(m, 'configured_key', side_effect=AssertionError('provider key')), \
                patch.object(m, 'daily', side_effect=AssertionError('daily')), \
                patch.object(m.CloudSession, 'read_control', side_effect=AssertionError('ledger')), \
                patch('benefit_monitor.collection_merge.merge', return_value={'status':'collection_merged'}) as merge:
            result = m.cloud_run(self.root, now=completed, store=store, merge_only=True)
            self.assertEqual(result['status'], 'collection_merged')
            merge.assert_called_once()
            for flags in [dict(check_only=False), dict(resume=True), dict(refresh_completed=True), dict(verify_auth=True)]:
                with self.assertRaises(ValueError):
                    m.cloud_run(self.root, now=completed, store=store, merge_only=True, **flags)
            with patch.dict(os.environ, GITHUB_EVENT_NAME='schedule'), self.assertRaises(ValueError):
                m.cloud_run(self.root, now=completed, store=store, merge_only=True)
        self.assertEqual(before, self.fixture.remote.files)

    def test_auto_republish_only_matches_recovery_attempt_and_never_opens_provider(self):
        m = self.module()
        store = self.fixture.store()
        state = dict(record=dict(blob='a'*40), claims={'a'*40:dict(producer=[21,1])})
        with patch.dict(os.environ, GITHUB_EVENT_NAME='workflow_run', BENEFIT_RECOVERY_PUBLISH='true',
                        RECOVERY_RUN='21', RECOVERY_ATTEMPT='1'), \
                patch.object(m,'configured_key',side_effect=AssertionError('provider')), \
                patch.object(m.CloudSession,'read_control',side_effect=AssertionError('ledger')), \
                patch('benefit_monitor.collection_recovery.read_state',return_value=(state,None)), \
                patch('benefit_monitor.collection_merge.merge') as merge, \
                patch('benefit_monitor.recovery_publish.deliver',return_value={'status':'dispatched_not_yet_verified'}) as send:
            result = m.cloud_run(self.root, now=NOW, store=store, republish=True)
            self.assertEqual(result['status'], 'dispatched_not_yet_verified')
            for key,value in [('RECOVERY_ATTEMPT','2'), ('RECOVERY_RUN','22')]:
                with patch.dict(os.environ,{key:value}):
                    self.assertEqual(m.cloud_run(self.root, now=NOW, store=store, republish=True)['status'], 'no_new_recovery')
            with patch.dict(os.environ, BENEFIT_RECOVERY_PUBLISH='false'), self.assertRaises(ValueError):
                m.cloud_run(self.root, now=NOW, store=store, republish=True)
            merge.assert_called_once()
            send.assert_called_once()

    def test_check_only_and_completed_day_never_collect(self):
        m=self.module()
        with patch.object(m,'daily',side_effect=AssertionError('must not collect')):
            result=m.cloud_run(self.root,now=NOW,store=self.fixture.store())
            self.assertEqual(result['status'],'check_passed');self.assertEqual(result['requests'],30)
            self.assertEqual(result['exhibitions'], {'status':'unavailable'})
            control=json.loads(self.fixture.store().read('control')[0])
            self.assertEqual(control['check']['code_sha'],'a'*40)
            self.assertEqual(control['check']['snapshot_sha256'],m.snapshot_digest(control))
            result=m.cloud_run(self.root,now=datetime.fromisoformat('2026-11-05T22:00:00+09:00'),check_only=False,store=self.fixture.store())
            self.assertEqual(result['status'],'already_completed_today')
        self.assertEqual(len(json.loads(self.fixture.store().read('control')[0])['days']),1)

    def test_limit_revision_upgrades_legacy_control_once_without_touching_rows(self):
        from benefit_monitor.store import save
        m=self.module()
        legacy=json.loads(self.fixture.store().read('control')[0])
        legacy['budget'].update(cap_microdollars=5_000_000,max_requests=200);legacy['budget'].pop('cap_kind',None)
        legacy.update(limit_revision=1)
        _,sha=self.fixture.store().read('control');self.fixture.store().write('control',json.dumps(legacy).encode(),sha)
        # Without the approved policy revision nothing changes.
        with patch.object(m,'daily',side_effect=AssertionError('must not collect')):
            self.assertFalse(m.cloud_run(self.root,now=NOW,store=self.fixture.store())['limit_revision_applied'])
        self.assertEqual(json.loads(self.fixture.store().read('control')[0])['budget']['max_requests'],200)
        save(self.root/'public/ai-cloud-trial.json',dict(self.fixture.policy,expires_at=None,limit_revision=3))
        with patch.object(m,'daily',side_effect=AssertionError('must not collect')):
            first=m.cloud_run(self.root,now=NOW,store=self.fixture.store())
            second=m.cloud_run(self.root,now=NOW,store=self.fixture.store())
        self.assertEqual((first['limit_revision_applied'],first['cap_kind'],first['expires_at']),(True,'monthly',None))
        self.assertFalse(second['limit_revision_applied'])
        control=json.loads(self.fixture.store().read('control')[0])
        self.assertEqual(control['budget']['requests'],legacy['budget']['requests'])
        self.assertEqual((control['days'],control['budget']['halted']),(legacy['days'],legacy['budget']['halted']))
        from benefit_monitor.cloud_state import validate_control
        bad=dict(control);bad['budget']=dict(control['budget'],max_requests=200)
        with self.assertRaises(ValueError):validate_control(self.root,bad)
        legacy_shape=json.loads(json.dumps(control));legacy_shape['budget'].pop('cap_kind')
        with self.assertRaises(ValueError):validate_control(self.root,legacy_shape)

    def test_unsettled_and_halted_block(self):
        m=self.module()
        for kind in ('reserved','halted'):
            control=json.loads(self.fixture.store().read('control')[0])
            if kind=='reserved':control['budget']['requests'].append({'id':'f'*64,'status':'reserved','reserved_microdollars':100,'charged_microdollars':0,'started_at':NOW.isoformat()})
            if kind=='halted':control['budget']['halted']=True
            _,sha=self.fixture.store().read('control');self.fixture.store().write('control',json.dumps(control).encode(),sha)
            with self.subTest(kind=kind),patch.object(m,'daily',side_effect=AssertionError('no paid work')):
                with self.assertRaises(ValueError):m.cloud_run(self.root,now=NOW,check_only=False,store=self.fixture.store())
            # Restore independent fixture baseline, preserving the immutable runtime blob.
            _,sha=self.fixture.store().read('control');self.fixture.store().write('control',json.dumps(self.fixture.control).encode(),sha)

    def test_inactive_expired_not_due_and_wait_do_not_mark_day(self):
        m=self.module()
        with patch.object(m,'daily',side_effect=AssertionError('no paid work')),patch.object(m,'disable_workflow') as disable:
            # No clock gate: before 06:00 the run still waits only for today's free collection.
            with patch.object(m,'todays_refresh',return_value='missing'),patch.object(m,'dispatch_refresh') as dispatch:
                self.assertEqual(m.cloud_run(self.root,now=NOW.replace(hour=5),check_only=False,store=self.fixture.store())['status'],'waiting_for_existing_refresh')
                dispatch.assert_not_called()
            with patch.object(m,'todays_refresh',return_value='running'):
                self.assertEqual(m.cloud_run(self.root,now=NOW,check_only=False,store=self.fixture.store())['status'],'waiting_for_existing_refresh')
            data=json.loads(self.fixture.store().read('control')[0]);data['active']=False
            _,sha=self.fixture.store().read('control');self.fixture.store().write('control',json.dumps(data).encode(),sha)
            self.assertEqual(m.cloud_run(self.root,now=NOW,check_only=False,store=self.fixture.store())['status'],'handoff_required')
        self.assertEqual(len(json.loads(self.fixture.store().read('control')[0])['days']),1)

    def test_attempt_is_remote_before_inner_daily_and_failure_cannot_retry(self):
        m=self.module()
        def inner(*args,**kwargs):
            control=json.loads(self.fixture.store().read('control')[0])
            self.assertEqual(control['days']['2026-11-06']['status'],'attempted')
            self.assertNotIn('2026-11-06',load(self.root/'cache/ai_daily/days.json',{})['days'])
            raise RuntimeError('fixture failure')
        with patch.object(m,'todays_refresh',return_value='ready'),patch.object(m,'daily',side_effect=inner):
            with self.assertRaises(RuntimeError):m.cloud_run(self.root,now=NOW,check_only=False,store=self.fixture.store())
        with patch.object(m,'daily',side_effect=AssertionError('no retry')):
            self.assertEqual(m.cloud_run(self.root,now=NOW,check_only=False,store=self.fixture.store())['status'],'previous_attempt_requires_review')
        self.assertEqual(json.loads(self.fixture.store().read('control')[0])['days']['2026-11-06']['status'],'failed')

    def test_completed_free_refresh_is_imported_before_ai_attempt(self):
        m=self.module();events=[]
        def restored(*args):events.append('public_holds_restored')
        def inner(*args,**kwargs):
            self.assertEqual(events,['public_holds_restored'])
            return {'status':'completed'}
        with patch.object(m,'restore_public',side_effect=restored),patch.object(m,'todays_refresh',return_value='ready'),patch.object(m,'daily',side_effect=inner),patch.object(m,'publish_snapshot',return_value={'status':'dispatched_not_yet_verified'}):
            m.cloud_run(self.root,now=NOW,check_only=False,store=self.fixture.store())

    def test_unresolved_budget_blocks_without_collecting_or_disabling(self):
        m=self.module()
        base=json.loads(self.fixture.store().read('control')[0])
        for kind in ('reserved','halted'):
            data=json.loads(json.dumps(base))
            if kind=='halted':data['budget']['halted']=True
            else:data['budget']['requests'].append({'id':'e'*64,'status':'reserved','reserved_microdollars':100,'charged_microdollars':0,'started_at':NOW.isoformat()})
            _,sha=self.fixture.store().read('control');self.fixture.store().write('control',json.dumps(data).encode(),sha)
            with self.subTest(kind=kind),patch.object(m,'daily',side_effect=AssertionError('no paid work')),patch.object(m,'disable_workflow') as disable:
                with self.assertRaisesRegex(ValueError,'manual review'):
                    m.cloud_run(self.root,now=NOW.replace(day=10),check_only=False,store=self.fixture.store())
                disable.assert_not_called()

    def test_new_public_hold_cannot_be_overwritten_or_dispatched(self):
        import inspect,subprocess
        from benefit_monitor.store import save
        m=self.module();store=self.fixture.store()
        self.assertIn('expected_sha',inspect.signature(m.publish_snapshot).parameters,'초기 공개 파일 lease 전달 필요')
        stale={'status':'ready','items':[{'id':'old-item'}]}
        newer={'status':'ready','items':[],'operational_state':{'items':{'old-item':{'hold_reason':'body_changed'}}}}
        save(self.root/'delivery/public/briefing.json',stale)
        remote={'data':newer}
        original_api=store._api
        def api(path):return {'private':False,'full_name':'Kim-Taesu/benefit-monitor'} if not path else original_api(path)
        def gh(args,**kwargs):
            if 'GET' in args:return subprocess.CompletedProcess(args,0,'b'*40+'\n','')
            import base64
            remote['data']=json.loads(base64.b64decode(json.loads(kwargs['input'])['content']))
            return subprocess.CompletedProcess(args,0,json.dumps({'commit':{'sha':'c'*40}}),'')
        with patch.object(store,'_api',side_effect=api),patch.object(m,'validate',return_value=stale),patch('benefit_monitor.mirror.subprocess.run',side_effect=gh),patch.object(m,'actions_request') as dispatch:
            with self.assertRaises(ValueError):m.publish_snapshot(self.root,store,NOW,KEY,expected_sha='a'*40)
            dispatch.assert_not_called()
        self.assertEqual(remote['data'],newer)

    def test_only_the_monthly_cap_stops_paid_work_and_it_never_disables_the_workflow(self):
        m=self.module()
        data=json.loads(self.fixture.store().read('control')[0])
        for n in range(40):data['days'][f'2026-09-{n%28+1:02d}' if n<28 else f'2026-08-{n-27:02d}']={'status':'failed'}
        data['budget']['requests'] += [{'id':f'{i:064x}','status':'failed','reserved_microdollars':0,'charged_microdollars':0,
                                       'started_at':'2026-11-06T01:00:00+00:00'} for i in range(100,400)]
        _,sha=self.fixture.store().read('control');self.fixture.store().write('control',json.dumps(data).encode(),sha)
        # 300 extra rows and 40 earlier run days are no limit: the run proceeds to the inner daily.
        with patch.object(m,'todays_refresh',return_value='ready'),patch.object(m,'daily',side_effect=RuntimeError('reached daily')):
            with self.assertRaisesRegex(RuntimeError,'reached daily'):
                m.cloud_run(self.root,now=NOW,check_only=False,store=self.fixture.store())
        data=json.loads(self.fixture.store().read('control')[0])
        data['days'].pop('2026-11-06',None)
        data['budget']['requests'].append({'id':'9'*64,'status':'completed','reserved_microdollars':29_997_720,
                                           'charged_microdollars':29_997_720,'started_at':'2026-11-06T02:00:00+00:00'})
        _,sha=self.fixture.store().read('control');self.fixture.store().write('control',json.dumps(data).encode(),sha)
        with patch.object(m,'disable_workflow') as disable,patch.object(m,'daily',side_effect=AssertionError('cap must stop paid work')):
            self.assertEqual(m.cloud_run(self.root,now=NOW,check_only=False,store=self.fixture.store())['status'],'trial_budget_limit')
            disable.assert_not_called()
        # The next Seoul calendar month starts with a fresh allowance.
        with patch.object(m,'todays_refresh',return_value='ready'),patch.object(m,'daily',side_effect=RuntimeError('reached daily')):
            with self.assertRaisesRegex(RuntimeError,'reached daily'):
                m.cloud_run(self.root,now=NOW.replace(month=12,day=1),check_only=False,store=self.fixture.store())

    def test_todays_crawl_window_reaches_the_snapshot_and_its_failure_never_blocks(self):
        m=self.module()
        window={'collect_started_at':'2026-11-06T03:21:00+09:00','collect_finished_at':'2026-11-06T03:47:00+09:00','collect_seconds':720}
        for crawl,expected in ((lambda get,now:window,window),(lambda get,now:1/0,None)):
            with self.subTest(expected=expected):
                with patch.object(m,'todays_refresh',return_value='ready'),patch.object(m.pipeline_timing,'crawl_window',side_effect=crawl),\
                        patch.object(m,'daily',return_value={'status':'completed'}),\
                        patch.object(m,'publish_snapshot',return_value={'status':'dispatched_not_yet_verified'}) as publish:
                    m.cloud_run(self.root,now=NOW,check_only=False,store=self.fixture.store(),refresh_completed=expected is None)
                self.assertEqual(publish.call_args.kwargs['crawl'],expected)

    def test_success_preserves_latest_child_budget_and_dispatch_is_not_deployment(self):
        m=self.module()
        def inner(*args,**kwargs):
            from benefit_monitor.cloud_state import CloudSession
            from benefit_monitor.trial_budget import TrialBudget
            session=CloudSession.from_context(self.root,self.fixture.store())
            budget=TrialBudget(self.fixture.budget_path,checkpoint=session.checkpoint_budget)
            budget.reserve('f'*64,1000);budget.settle('f'*64,100,{'input_tokens':100,'output_tokens':180},'a'*64)
            return {'status':'completed'}
        with patch.object(m,'todays_refresh',return_value='ready'),patch.object(m,'daily',side_effect=inner),patch.object(m,'publish_snapshot',return_value={'status':'dispatched_not_yet_verified'}):
            result=m.cloud_run(self.root,now=NOW,check_only=False,store=self.fixture.store())
        remote=json.loads(self.fixture.store().read('control')[0])
        self.assertEqual(len(remote['budget']['requests']),31);self.assertEqual(remote['days']['2026-11-06']['status'],'completed')
        self.assertEqual(result['delivery']['status'],'dispatched_not_yet_verified')

    def test_todays_free_collection_snapshot_is_handed_to_the_inner_run(self):
        m=self.module();seen={}
        def inner(*args,**kwargs):
            seen.update(kwargs);return {'status':'completed'}
        snapshot={'schema_version':1,'collected_at':NOW.isoformat()}
        with patch.object(m,'todays_refresh',return_value='ready'),patch.object(m,'daily',side_effect=inner),\
             patch.object(m.collection_snapshot,'restore',return_value=snapshot),\
             patch.object(m,'publish_snapshot',return_value={'status':'dispatched_not_yet_verified'}):
            m.cloud_run(self.root,now=NOW,check_only=False,store=self.fixture.store())
        self.assertIs(seen['snapshot'],snapshot)
        policy=load(self.root/'ai-automation.json',{})
        self.assertEqual((policy['max_ai_verifications_per_day'],policy['max_ai_candidates_per_day']),(40,40))
        self.assertIs(policy['investigate_missing_conditions'],True)

    def test_day_review_runs_after_publication_and_its_failure_never_fails_the_day(self):
        m=self.module();order=[]
        publish=lambda *a,**k:order.append('publish') or {'status':'dispatched_not_yet_verified'}
        review=lambda *a,**k:order.append('review') or {'usage':{'research':{'requests':1}},'gate_corpus':{'status':'ok'}}
        with patch.object(m,'todays_refresh',return_value='ready'),patch.object(m,'daily',return_value={'status':'completed'}),\
                patch.object(m.collection_snapshot,'restore',return_value=None),patch.object(m,'publish_snapshot',side_effect=publish),\
                patch.object(m,'day_review',side_effect=review):
            result=m.cloud_run(self.root,now=NOW,check_only=False,store=self.fixture.store())
        self.assertEqual(order,['publish','review'])
        self.assertEqual((result['status'],result['gate_corpus']),('completed',{'status':'ok'}))

    def test_runtime_is_saved_again_after_the_review(self):
        # 2026-11-28: the review's probe record and cached answer were written after the only runtime save and lost,
        # so every later run stopped on "completed response missing" for the same probe.
        m=self.module();order=[];real=m.CloudSession.save_runtime
        def save(session):
            order.append('save');return real(session)
        def review(root,*a,**k):
            order.append('review');(Path(root)/'cache/ops_review').mkdir(parents=True,exist_ok=True)
            (Path(root)/'cache/ops_review/days.json').write_text('{"days":{}}');return {'ops_review':{'status':'completed'}}
        with patch.object(m,'todays_refresh',return_value='ready'),patch.object(m,'daily',return_value={'status':'completed'}),\
                patch.object(m.collection_snapshot,'restore',return_value=None),\
                patch.object(m,'publish_snapshot',return_value={'status':'dispatched_not_yet_verified'}),\
                patch.object(m,'day_review',side_effect=review),patch.object(m.CloudSession,'save_runtime',save):
            result=m.cloud_run(self.root,now=NOW,check_only=False,store=self.fixture.store())
        self.assertEqual(order[-2:],['review','save'])
        self.assertEqual((result['status'],result['after_review_save']),('completed','ok'))
        from benefit_monitor.age_state import _entries
        self.assertIn('cache/ops_review/days.json',[name for name,_ in _entries(self.root)[0]])

    def test_day_review_errors_are_contained(self):
        m=self.module()
        with patch.object(m,'todays_refresh',return_value='ready'),patch.object(m,'daily',return_value={'status':'completed'}),\
                patch.object(m.collection_snapshot,'restore',return_value=None),\
                patch.object(m,'publish_snapshot',return_value={'status':'dispatched_not_yet_verified'}),\
                patch('benefit_monitor.gate_corpus.daily',side_effect=RuntimeError('boom')):
            result=m.cloud_run(self.root,now=NOW,check_only=False,store=self.fixture.store())
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['gate_corpus'],{'status':'failed','reason':'RuntimeError'})

    def test_investigation_can_be_disabled_without_raising_daily_allowance(self):
        m=self.module()
        with patch.object(m,'todays_refresh',return_value='ready'),patch.object(m,'daily',return_value={'status':'completed'}),patch.object(m.collection_snapshot,'restore',return_value=None),patch.object(m,'publish_snapshot',return_value={'status':'dispatched_not_yet_verified'}):
            result=m.cloud_run(self.root,now=NOW,check_only=False,store=self.fixture.store(),investigate=False)
        policy=load(self.root/'ai-automation.json',{})
        self.assertIs(policy['investigate_missing_conditions'],False)
        self.assertEqual(policy['max_ai_candidates_per_day'],40)
        self.assertEqual(result['status'],'completed')
        with patch.dict(os.environ,{'GITHUB_EVENT_NAME':'schedule'}):
            result=m.cloud_run(self.root,now=NOW,store=self.fixture.store())
        self.assertEqual(result['status'],'check_passed')

    def test_todays_refresh_counts_collecting_runs_and_ignores_other_days(self):
        m=self.module()
        def store(rows):
            class Fake:
                def _api(self,path):
                    event=path.split('event=')[1].split('&')[0]
                    return {'workflow_runs':[r for r in rows if r['event']==event]}
            return Fake()
        run=lambda event,day,status='completed',conclusion='success':dict(event=event,status=status,conclusion=conclusion,
            created_at=f'2026-11-{day}T00:10:00+09:00')
        self.assertEqual(m.todays_refresh(store([run('schedule','05')]),NOW),'missing')
        self.assertEqual(m.todays_refresh(store([run('workflow_dispatch','06')]),NOW),'ready')
        self.assertEqual(m.todays_refresh(store([run('schedule','06'),run('workflow_dispatch','06','in_progress',None)]),NOW),'running')
        self.assertEqual(m.todays_refresh(store([run('schedule','06',conclusion='failure')]),NOW),'failed')

    def test_missing_refresh_is_dispatched_once_only_after_ten(self):
        m=self.module()
        with patch.object(m,'daily',side_effect=AssertionError('no paid work')),patch.object(m,'todays_refresh',return_value='missing'),\
                patch.object(m,'dispatch_refresh') as dispatch:
            early=m.cloud_run(self.root,now=NOW.replace(hour=9),check_only=False,store=self.fixture.store())
            dispatch.assert_not_called()
            late=m.cloud_run(self.root,now=NOW.replace(hour=10),check_only=False,store=self.fixture.store())
            dispatch.assert_called_once()
        self.assertEqual((early['status'],early['refresh'],late['status']),('waiting_for_existing_refresh','missing','refresh_dispatched'))
        with patch.object(m,'daily',side_effect=AssertionError('no paid work')),patch.object(m,'todays_refresh',return_value='running'),\
                patch.object(m,'dispatch_refresh',side_effect=AssertionError('no second dispatch')):
            self.assertEqual(m.cloud_run(self.root,now=NOW.replace(hour=11),check_only=False,store=self.fixture.store())['status'],
                             'waiting_for_existing_refresh')
        self.assertNotIn('2026-11-06',json.loads(self.fixture.store().read('control')[0])['days'])

    def test_workflow_run_event_is_trusted(self):
        m=self.module()
        with patch.dict(os.environ,{'GITHUB_EVENT_NAME':'workflow_run'}):m.trusted_environment()
        with patch.dict(os.environ,{'GITHUB_EVENT_NAME':'pull_request_target'}),self.assertRaises(ValueError):m.trusted_environment()

    def test_refused_measurement_request_is_reported_apart_from_the_day(self):
        m=self.module()
        def inner(*args,**kwargs):
            from benefit_monitor.cloud_state import CloudSession
            from benefit_monitor.trial_budget import TrialBudget
            session=CloudSession.from_context(self.root,self.fixture.store())
            budget=TrialBudget(self.fixture.budget_path,checkpoint=session.checkpoint_budget)
            budget.reserve('e'*64,1000);budget.fail('e'*64,'http_400','effort not supported',halt=False)
            return {'status':'completed','measurement':{'request_ids':['e'*64],'today':[],'summary':[]}}
        with patch.object(m,'todays_refresh',return_value='ready'),patch.object(m,'daily',side_effect=inner),patch.object(m,'publish_snapshot',return_value={'status':'dispatched_not_yet_verified'}):
            result=m.cloud_run(self.root,now=NOW,check_only=False,store=self.fixture.store())
        self.assertEqual((result['status'],result['provider_failures'],result['halted']),('completed',[],False))
        self.assertEqual(result['measurement'],{'today':[],'summary':[],'provider_failures':['http_400']})
        self.assertEqual(result['picks']['benefit'],{'status':None,'source':None,'model':None,'errors':[],'detail':[]})
        self.assertEqual(m.exit_code(result),0)

    def test_pick_report_keeps_codes_only(self):
        from benefit_monitor.cloud_daily import pick_report
        report=pick_report({'benefit':{'status':'completed','source':'rule','model':{'status':'rejected_draft','run_id':'r'},
                                       'errors':['price'],'detail':['line:무료']},'festival':None})
        self.assertEqual(report['benefit'],{'status':'completed','source':'rule','model':'rejected_draft','errors':['price'],'detail':['line:무료']})
        self.assertEqual(report['festival'],{'status':None,'source':None,'model':None,'errors':[],'detail':[]})

    def test_provider_rejection_finishes_day_but_exits_red(self):
        m=self.module()
        def inner(*args,**kwargs):
            from benefit_monitor.cloud_state import CloudSession
            from benefit_monitor.trial_budget import TrialBudget
            session=CloudSession.from_context(self.root,self.fixture.store())
            budget=TrialBudget(self.fixture.budget_path,checkpoint=session.checkpoint_budget)
            budget.reserve('f'*64,1000);budget.fail('f'*64,'http_400','grammar too large')
            return {'status':'completed'}
        with patch.object(m,'todays_refresh',return_value='ready'),patch.object(m,'daily',side_effect=inner),patch.object(m,'publish_snapshot',return_value={'status':'dispatched_not_yet_verified'}):
            result=m.cloud_run(self.root,now=NOW,check_only=False,store=self.fixture.store())
        self.assertEqual((result['status'],result['provider_failures'],result['halted']),('completed_with_provider_failure',['http_400'],True))
        self.assertEqual(m.exit_code(result),1)
        self.assertEqual(m.exit_code({'status':'completed'}),0)
        self.assertEqual(json.loads(self.fixture.store().read('control')[0])['days']['2026-11-06']['status'],'completed')

    def test_luna_check_uses_selected_secret_without_changing_ledger(self):
        import io
        m = self.module()
        before = json.loads(self.fixture.store().read('control')[0])['budget']
        info = {'object':'model','id':'gpt-6-luna'}
        with patch.dict(os.environ, BENEFIT_AI_MODEL='gpt-6-luna', OPENAI_API_KEY='openai-fixture-credential'), \
                patch.object(m, 'network_open',return_value=io.BytesIO(json.dumps(info).encode())) as send, \
                patch.object(m, 'daily',side_effect=AssertionError('no paid work')):
            result = m.cloud_run(self.root,now=NOW,store=self.fixture.store(),verify_auth=True)
        self.assertEqual((result['model'],result['provider_auth']),('gpt-6-luna','passed'))
        req = send.call_args.args[0]
        self.assertEqual(req.full_url,'https://api.openai.com/v1/models/gpt-6-luna')
        self.assertEqual(req.get_header('Authorization'),'Bearer openai-fixture-credential')
        self.assertEqual(json.loads(self.fixture.store().read('control')[0])['budget'],before)

    def test_rotated_secret_check_and_auth_recovery_preserve_requests(self):
        m = self.module()
        def halt(control):
            self.rejected_today(control, code='http_401')
            control['budget']['halted'] = True
        before = self.put_control(halt)
        new_key = 'sk-ant-replacement-fixture'
        with patch.dict(os.environ, {'ANTHROPIC_API_KEY': new_key}), \
                patch.object(m, 'daily', side_effect=AssertionError('no paid work')), \
                patch.object(m, 'verify_provider_key') as verify:
            verify.side_effect = ValueError('Anthropic authentication check failed: HTTP 401')
            with self.assertRaisesRegex(ValueError, 'HTTP 401'):
                m.cloud_run(self.root, now=NOW, store=self.fixture.store(), verify_auth=True)
            self.assertEqual(json.loads(self.fixture.store().read('control')[0]), before)
            verify.side_effect = None
            result = m.cloud_run(self.root, now=NOW, store=self.fixture.store(), verify_auth=True)
        self.assertEqual((result['status'], result['provider_auth'], result['halt_resumed']),
                         ('check_passed', 'passed', True))
        verify.assert_called_with(new_key, before['budget']['model'])
        after = json.loads(self.fixture.store().read('control')[0])
        self.assertFalse(after['budget']['halted'])
        self.assertEqual(after['budget']['requests'], before['budget']['requests'])
        self.assertEqual(after['days'], before['days'])

    def test_reviewed_halt_is_released_only_by_manual_dispatch_and_keeps_rows(self):
        m=self.module()
        control=json.loads(self.fixture.store().read('control')[0])
        control['budget']['requests'].append({'id':'f'*64,'status':'failed','reserved_microdollars':100,'charged_microdollars':0,
                                              'started_at':NOW.isoformat(),'error_code':'http_400'})
        control['budget']['halted']=True
        _,sha=self.fixture.store().read('control');self.fixture.store().write('control',json.dumps(control).encode(),sha)
        with patch.object(m,'daily',side_effect=AssertionError('no paid work')):
            with self.assertRaises(ValueError):m.cloud_run(self.root,now=NOW,store=self.fixture.store())
            with patch.dict(os.environ,{'GITHUB_EVENT_NAME':'schedule'}),self.assertRaisesRegex(ValueError,'manual'):
                m.cloud_run(self.root,now=NOW,check_only=False,store=self.fixture.store(),resume=True)
            result=m.cloud_run(self.root,now=NOW,store=self.fixture.store(),resume=True)
            again=m.cloud_run(self.root,now=NOW,store=self.fixture.store(),resume=True)
        self.assertEqual((result['status'],result['halt_resumed'],again['halt_resumed']),('check_passed',True,False))
        remote=json.loads(self.fixture.store().read('control')[0])['budget']
        self.assertFalse(remote['halted']);self.assertEqual(remote['requests'],control['budget']['requests'])
        self.assertEqual(len(remote['manual_reviews']),len(control['budget'].get('manual_reviews',[]))+1)
        reserved=json.loads(self.fixture.store().read('control')[0])
        reserved['budget']['halted']=True
        reserved['budget']['requests'].append({'id':'e'*64,'status':'reserved','reserved_microdollars':100,'charged_microdollars':0,'started_at':NOW.isoformat()})
        _,sha=self.fixture.store().read('control');self.fixture.store().write('control',json.dumps(reserved).encode(),sha)
        with self.assertRaisesRegex(ValueError,'inflight'):m.cloud_run(self.root,now=NOW,store=self.fixture.store(),resume=True)

    def put_control(self,mutate):
        control=json.loads(self.fixture.store().read('control')[0]);mutate(control)
        _,sha=self.fixture.store().read('control');self.fixture.store().write('control',json.dumps(control).encode(),sha)
        return control

    def rejected_today(self,control,code='http_400',charged=0,status='failed'):
        control['days']['2026-11-06']={'status':'completed'}
        control['budget']['requests'].append({'id':'f'*64,'status':status,'reserved_microdollars':13012,'charged_microdollars':charged,
                                              'started_at':'2026-11-05T23:02:15+00:00','error_code':code})

    def test_rejected_day_is_retried_once_by_manual_dispatch_and_keeps_history(self):
        m=self.module();seen=[]
        before=self.put_control(lambda c:(self.rejected_today(c),c['budget'].update(halted=True)))
        def inner(*args,**kwargs):
            seen.append(load(self.root/'cache/ai_daily/days.json',{})['days'])
            self.assertEqual(json.loads(self.fixture.store().read('control')[0])['days']['2026-11-06']['status'],'attempted')
            return {'status':'completed'}
        with patch.object(m,'todays_refresh',return_value='ready'),patch.object(m,'daily',side_effect=inner),\
                patch.object(m,'publish_snapshot',return_value={'status':'dispatched_not_yet_verified'}):
            with patch.dict(os.environ,{'GITHUB_EVENT_NAME':'schedule'}),self.assertRaisesRegex(ValueError,'manual'):
                m.cloud_run(self.root,now=NOW,check_only=False,store=self.fixture.store(),retry=True)
            result=m.cloud_run(self.root,now=NOW,check_only=False,store=self.fixture.store(),retry=True,resume=True)
            with self.assertRaisesRegex(ValueError,'not eligible'):
                m.cloud_run(self.root,now=NOW,check_only=False,store=self.fixture.store(),retry=True)
            self.assertEqual(m.cloud_run(self.root,now=NOW,check_only=False,store=self.fixture.store())['status'],'already_completed_today')
        self.assertEqual((result['status'],result['retried_day']),('completed',True))
        self.assertFalse(json.loads(self.fixture.store().read('control')[0])['budget']['halted'])
        self.assertNotIn('2026-11-06',seen[0])
        remote=json.loads(self.fixture.store().read('control')[0])
        day=remote['days']['2026-11-06']
        self.assertEqual((day['status'],day['retry_of']['status'],day['retry_of']['request_ids']),('completed','completed',['f'*64]))
        self.assertEqual(remote['budget']['requests'],before['budget']['requests'])
        self.assertEqual(len(remote['days']),len(before['days']))

    def test_retry_refuses_billed_or_non_rejection_days(self):
        m=self.module()
        base=json.loads(self.fixture.store().read('control')[0])
        cases={'billed':dict(charged=5),'server error':dict(code='http_529'),'completed request':dict(status='completed',code='')}
        for name,kwargs in cases.items():
            with self.subTest(name=name):
                self.put_control(lambda c:(c.clear(),c.update(json.loads(json.dumps(base))),self.rejected_today(c,**kwargs)))
                with patch.object(m,'todays_refresh',return_value='ready'),patch.object(m,'daily',side_effect=AssertionError('no paid work')),\
                        self.assertRaisesRegex(ValueError,'rejected unbilled'):
                    m.cloud_run(self.root,now=NOW,check_only=False,store=self.fixture.store(),retry=True)
        self.put_control(lambda c:(c.clear(),c.update(json.loads(json.dumps(base)))))
        with patch.object(m,'todays_refresh',return_value='ready'),self.assertRaisesRegex(ValueError,'not eligible'):
            m.cloud_run(self.root,now=NOW,check_only=False,store=self.fixture.store(),retry=True)

    def test_grammar_probe_only_is_manual_marks_no_day_and_reports_red_on_rejection(self):
        m=self.module();made=[]
        class Fake:
            def __init__(self,folder,budget,key):made.append(budget)
            def grammar_probe(self,schema,variant='baseline'):
                probed.append(variant);return {'status':outcome[0],'schema_sha256':'0'*64,'cached':False}
            def web_search_probe(self):
                probed.append('web_search');return {'status':outcome[0],'schema_sha256':'1'*64,'cached':False}
        outcome=['passed'];probed=[]
        with patch.object(m,'AIClient',Fake),patch.object(m,'daily',side_effect=AssertionError('no daily')),\
                patch.object(m,'disable_workflow') as disable:
            with patch.dict(os.environ,{'GITHUB_EVENT_NAME':'schedule'}),self.assertRaisesRegex(ValueError,'manual'):
                m.cloud_run(self.root,now=NOW,store=self.fixture.store(),probe_only=True)
            passed=m.cloud_run(self.root,now=NOW,store=self.fixture.store(),probe_only=True)
            outcome[0]='rejected'
            rejected=m.cloud_run(self.root,now=NOW,store=self.fixture.store(),probe_only=True)
        self.assertEqual((passed['status'],rejected['status']),('probe_passed','probe_rejected'))
        self.assertEqual((m.exit_code(passed),m.exit_code(rejected)),(0,1))
        self.assertEqual(len(made),2);disable.assert_not_called()
        # Research, the nine other kinds (two stage 2 checks added 2026-11-20), then the two measurement variants.
        # Research, the ten other kinds (ops_review added 2026-11-25), the web search tool (2026-11-20), then the two
        # measurement variants.
        self.assertEqual(probed[:14],['baseline']*11+['web_search','adaptive-medium','adaptive-high'])
        self.assertEqual(set(passed['probes']),{'topic','verify','grocery','health','festival','benefit','subscription',
                                                'notice_triage','festival_check','ops_review','web_search',
                                                'festival:adaptive-medium','festival:adaptive-high'})
        self.assertNotIn('2026-11-06',json.loads(self.fixture.store().read('control')[0])['days'])

    def test_runtime_near_its_size_limit_stops_before_any_paid_call_or_day_use(self):
        import contextlib,io
        m=self.module()
        with patch.object(m,'runtime_headroom',return_value='runtime_packed_near_limit'),\
                patch.object(m,'todays_refresh',return_value='ready'),\
                patch.object(m,'daily',side_effect=AssertionError('no paid work')),\
                patch.object(m,'AIClient',side_effect=AssertionError('no paid probe')):
            full=m.cloud_run(self.root,now=NOW,check_only=False,store=self.fixture.store())
            probe=m.cloud_run(self.root,now=NOW,store=self.fixture.store(),probe_only=True)
        self.assertEqual((full['status'],full['reason']),('runtime_too_large','runtime_packed_near_limit'))
        self.assertEqual(probe['status'],'runtime_too_large')
        with contextlib.redirect_stdout(io.StringIO()):self.assertEqual(m.exit_code(full),1)
        self.assertNotIn('2026-11-06',json.loads(self.fixture.store().read('control')[0])['days'])

    def test_run_status_is_uploaded_before_the_snapshot_is_published(self):
        from benefit_monitor import auto_release
        m=self.module()
        for inner,state in (('credit_exhausted','credit_exhausted'),('completed','ok')):
            events=[]
            def publish(root,*a,**k):
                events.append(('snapshot',auto_release.load_status(root)['state']));return {'status':'dispatched_not_yet_verified'}
            control=json.loads(self.fixture.store().read('control')[0]);control['days'].pop('2026-11-06',None)
            _,sha=self.fixture.store().read('control');self.fixture.store().write('control',json.dumps(control).encode(),sha)
            with self.subTest(inner=inner),patch.object(m,'todays_refresh',return_value='ready'),\
                    patch.object(m,'daily',return_value={'status':inner}),patch.object(m,'publish_snapshot',side_effect=publish),\
                    patch.object(m,'upload_ai_status',side_effect=lambda root,store:events.append('upload')):
                m.cloud_run(self.root,now=NOW,check_only=False,store=self.fixture.store())
                self.assertEqual(events,['upload',('snapshot',state)])

    def test_runtime_headroom_reports_real_archive_limits(self):
        from benefit_monitor import age_state
        self.assertIsNone(age_state.runtime_headroom(self.root))
        with patch.object(age_state,'PREFLIGHT_FILES',0):
            save=self.root/'cache/ai_review/state.json';save.parent.mkdir(parents=True,exist_ok=True);save.write_text('{}')
            self.assertEqual(age_state.runtime_headroom(self.root),'runtime_files_near_limit')
        with patch.object(age_state,'MAX_FILES',0):
            self.assertEqual(age_state.runtime_headroom(self.root),'runtime_over_limit')


class TabPickUploadTests(unittest.TestCase):
    """Festival and benefit picks (2026-11-14) go to briefing-data like the grocery pick."""
    setUp,module=CloudDailyTests.setUp,CloudDailyTests.module

    def test_upload_tab_picks_writes_each_existing_pick(self):
        import base64
        from benefit_monitor.store import save
        m=self.module()
        save(self.root/'cache/festival_pick/pick.json',{'source':'ai','day':'2026-11-06'})
        save(self.root/'cache/benefit_pick/pick.json',None)
        calls=[]
        class Fake:
            def _api(self,path,body=None):
                calls.append((path,body))
                if body is None:raise ValueError('404')
                return {}
        self.assertEqual(m.upload_tab_picks(self.root,Fake()),['ai-festival-pick.json'])
        written=[(p,b) for p,b in calls if b is not None]
        self.assertEqual([p for p,_ in written],['contents/ai-festival-pick.json'])
        self.assertEqual(written[0][1]['branch'],'briefing-data')
        self.assertEqual(json.loads(base64.b64decode(written[0][1]['content'])),{'source':'ai','day':'2026-11-06'})

    def test_upload_failure_is_swallowed(self):
        from benefit_monitor.store import save
        m=self.module()
        save(self.root/'cache/benefit_pick/pick.json',{'source':'rule'})
        class Broken:
            def _api(self,path,body=None):raise RuntimeError('network')
        self.assertEqual(m.upload_tab_picks(self.root,Broken()),[])

if __name__=='__main__':unittest.main()
