import io
import json
from pathlib import Path
import tempfile
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
import unittest
from unittest.mock import patch

from benefit_monitor import cost_policy

ROOT=Path(__file__).resolve().parents[1]
NOW=datetime(2026,11,5,12,tzinfo=ZoneInfo('Asia/Seoul'))

class Response(io.BytesIO):
    headers={'Content-Type':'text/html; charset=utf-8'}


class AIReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=ROOT);self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.config={'sources':[{'id':'seoul','domains':['www.seoul.go.kr'],'routes':[],'feed_url':None}]}
        (self.root/'sources.yaml').write_text(json.dumps(self.config))
        self.candidate={'source':'seoul','url':'https://www.seoul.go.kr/news/1','title':'공식 프로그램','summary':'검토 대기','needs_recheck':True}
        for name in ('README.md','research.md','research-extraction.md','schemas/research-extraction-v3.schema.json'):
            path=self.root/'docs/ai'/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text('테스트용 지침')
        self.requests=[]
        self.page=b'<html><main>Program application and verified official details for a public benefit. Full conditions and deadlines require manual review.</main></html>'
        cost_policy.reset(60)

    def transport(self,request):
        self.requests.append(request.full_url)
        return Response(b'User-agent: *\nAllow: /' if request.full_url.endswith('/robots.txt') else self.page)

    def run_review(self,execute=True,now=NOW):
        from benefit_monitor.ai_review import review_candidates
        return review_candidates(self.root,[self.candidate],now,2,execute)

    def test_collection_body_to_model_to_private_review_and_unchanged_skip(self):
        with patch('benefit_monitor.official_reader.network_open',side_effect=self.transport),patch('benefit_monitor.ai_review.invoke',return_value={'status':'validated_draft','run_id':'a'*64}):
            first=self.run_review();second=self.run_review()
        self.assertEqual(first['queued'],1)
        self.assertEqual(second['skipped_unchanged'],1)
        self.assertEqual(cost_policy.budget.used,2)
        queued=list((self.root/'cache/ai_review/queue').glob('*.json'))
        self.assertEqual(len(queued),1)
        value=json.loads(queued[0].read_text())
        self.assertFalse(value['publication_approved'])
        self.assertEqual(value['review_status'],'pending_human_review')
        self.assertEqual(value['model_status'],'validated_draft')
        self.assertFalse((self.root/'public/verified.json').exists())

    def test_rejected_model_is_retried_once_on_a_later_day_only(self):
        # 2026-11-10: a rejected answer is retried once on a later day (same body), never the same day.
        with patch('benefit_monitor.official_reader.network_open',side_effect=self.transport),patch('benefit_monitor.ai_review.invoke',return_value={'status':'rejected_draft','run_id':'b'*64}) as model:
            first=self.run_review();same_day=self.run_review()
            later=self.run_review(now=NOW+timedelta(days=1));third=self.run_review(now=NOW+timedelta(days=2))
        self.assertEqual(first['rejected'],1)
        self.assertEqual(same_day['skipped_unchanged'],1)
        self.assertEqual(later['rejected'],1)
        self.assertEqual(third['skipped_unchanged'],1)
        self.assertEqual(model.call_count,2)
        entry=json.loads(next((self.root/'cache/ai_review/queue').glob('*.json')).read_text())
        self.assertEqual(entry['model_status'],'rejected_draft')

    def test_unchanged_candidates_do_not_use_the_daily_paid_limit(self):
        from benefit_monitor.ai_review import review_candidates
        others=[dict(self.candidate,url=f'https://www.seoul.go.kr/news/{n}',title=f'zzqq notice {n}') for n in (2,3)]
        pages={}
        def transport(request):
            self.requests.append(request.full_url)
            if request.full_url.endswith('/robots.txt'):return Response(b'User-agent: *\nAllow: /')
            return Response(pages.get(request.full_url,self.page.replace(b'</main>',request.full_url.encode()+b'</main>')))
        with patch('benefit_monitor.official_reader.network_open',side_effect=transport),patch('benefit_monitor.ai_review.invoke',return_value={'status':'validated_draft','run_id':'a'*64}) as model, \
             patch('benefit_monitor.ai_review.auto_decide',return_value={'publish':False,'reasons':['test'],'record':None}):
            review_candidates(self.root,[self.candidate]+others,NOW,3,True)
            # The other two pages change; the first stays the same and is skipped without using the limit of 2.
            for n in (2,3):pages[f'https://www.seoul.go.kr/news/{n}']=self.page.replace(b'</main>',f' changed {n}</main>'.encode())
            result=review_candidates(self.root,[self.candidate]+others,NOW+timedelta(days=1),2,True)
        self.assertEqual(result['skipped_unchanged'],1)
        self.assertEqual(result['queued'],2)
        self.assertEqual(model.call_count,5)

    def test_daily_candidate_limit_is_forty(self):
        from benefit_monitor.ai_review import review_candidates, MAX_RESEARCH
        self.assertEqual(MAX_RESEARCH,40)
        with self.assertRaises(ValueError):review_candidates(self.root,[],NOW,41,False)

    def test_no_spend_default_stages_input_then_explicit_execution_works(self):
        with patch('benefit_monitor.official_reader.network_open',side_effect=self.transport),patch('benefit_monitor.ai_review.invoke',side_effect=AssertionError('no spend')):
            staged=self.run_review(execute=False)
        self.assertEqual(staged['awaiting_api'],1)
        with patch('benefit_monitor.ai_review.invoke',return_value={'status':'rejected_draft','run_id':'c'*64}):
            result=self.run_review(execute=True)
        self.assertEqual(result['rejected'],1)

    def test_changed_body_creates_new_review_and_source_cooldown_survives_restart(self):
        from benefit_monitor.official_reader import OfficialReader
        with patch('benefit_monitor.official_reader.network_open',side_effect=self.transport),patch('benefit_monitor.ai_review.invoke',return_value={'status':'rejected_draft','run_id':'d'*64}):
            self.run_review()
            self.page=b'<html><main>Changed benefit with new eligibility and new application deadline. The official terms also explain costs and cancellation conditions.</main></html>'
            later=self.run_review(now=NOW+timedelta(hours=7))
        self.assertEqual(len(later['changed_ids']),1)
        self.assertEqual(len(list((self.root/'cache/ai_review/queue').glob('*.json'))),2)
        cost_policy.reset(60)
        # Three consecutive host-level failures (each retried once) start the cooldown.
        with patch('benefit_monitor.official_reader.network_open',side_effect=TimeoutError):
            for _ in range(3):
                with self.assertRaises(TimeoutError):OfficialReader(self.root,NOW+timedelta(hours=14)).read(self.candidate)
        used=cost_policy.budget.used
        with patch('benefit_monitor.official_reader.network_open',side_effect=AssertionError('cooldown')):
            with self.assertRaisesRegex(ValueError,'cooldown'):OfficialReader(self.root,NOW+timedelta(hours=14,minutes=1)).read(self.candidate)
        self.assertEqual(cost_policy.budget.used,used)

    def test_robots_and_budget_cannot_be_bypassed(self):
        from benefit_monitor.official_reader import OfficialReader
        cost_policy.reset(1)
        with patch('benefit_monitor.official_reader.network_open',side_effect=self.transport):
            with self.assertRaises(RuntimeError):OfficialReader(self.root,NOW).read(self.candidate)
        self.assertEqual(cost_policy.budget.used,1)
        other=self.root/'other';other.mkdir();(other/'sources.yaml').write_text(json.dumps(self.config))
        cost_policy.reset(60)
        with patch('benefit_monitor.official_reader.network_open',return_value=Response(b'User-agent: *\nDisallow: /')):
            with self.assertRaisesRegex(ValueError,'robots'):OfficialReader(other,NOW).read(self.candidate)
        self.assertEqual(cost_policy.budget.used,1)

    def test_existing_collection_cli_opt_in_shares_budget_and_default_stays_free(self):
        from benefit_monitor.cli import run
        path=self.root/'incoming.json';path.write_text(json.dumps([self.candidate]))
        with patch('benefit_monitor.official_reader.network_open',side_effect=self.transport),patch('benefit_monitor.ai_review.invoke',side_effect=AssertionError('no API grant')):
            report=run(self.root,path,online=True,now=NOW,ai_review=True,ai_execute=False)
        self.assertEqual(report['ai_review']['awaiting_api'],1)
        self.assertEqual(report['cost_policy']['public_http_requests'],2)
        with patch('benefit_monitor.official_reader.network_open',side_effect=AssertionError('default is offline')):
            normal=run(self.root,path,now=NOW)
        self.assertNotIn('ai_review',normal)

    def test_discovery_leads_are_read_before_other_unchecked_candidates(self):
        # 2026-12-01: leads came after the widened district listing and were never reached.
        from benefit_monitor.ai_review import review_candidates
        from benefit_monitor.discovery_search import SUMMARY
        plain={'source':'seoul','url':'https://www.seoul.go.kr/news/1','title':'구 소식','summary':'자치구 뉴스','needs_recheck':True}
        lead={'source':'seoul','url':'https://www.seoul.go.kr/news/2','title':'스케이트장','summary':SUMMARY,'needs_recheck':True}
        with patch('benefit_monitor.official_reader.network_open',side_effect=self.transport), \
             patch('benefit_monitor.ai_review.invoke',side_effect=AssertionError('no API grant')):
            review_candidates(self.root,[plain,lead],NOW,1,False)
        pages=[u for u in self.requests if not u.endswith('/robots.txt')]
        self.assertEqual(pages[0],'https://www.seoul.go.kr/news/2')

    def test_cli_discovery_leads_join_research_only_when_asked(self):
        # 2026-11-25: discovery search leads become ordinary review candidates in the same run.
        from benefit_monitor.cli import run
        lead={'source':'seoul','url':'https://www.seoul.go.kr/news/9','title':'윈터 스케이트장','summary':'발굴','needs_recheck':True}
        incoming=self.root/'incoming.json';incoming.write_text('[]')
        with patch('benefit_monitor.official_reader.network_open',side_effect=self.transport), \
             patch('benefit_monitor.discovery_search.run',return_value=([lead],{'status':'done','new_leads':1})) as discover, \
             patch('benefit_monitor.ai_review.invoke',side_effect=AssertionError('no API grant')):
            report=run(self.root,incoming,online=True,now=NOW,ai_review=True,ai_discover=True)
            self.assertEqual(discover.call_args.kwargs['execute'],False)
            self.assertEqual(report['ai_discovery'],{'status':'done','new_leads':1})
            self.assertEqual(report['ai_review']['awaiting_api'],1)
            self.assertIn('https://www.seoul.go.kr/news/9',self.requests)
            self.requests.clear()
            plain=run(self.root,incoming,online=True,now=NOW,ai_review=True)
            self.assertEqual(discover.call_count,1)
        self.assertNotIn('ai_discovery',plain)

    def test_cli_brings_back_delisted_drafts_but_not_dismissed_ones(self):
        # 2026-11-14: a held draft the gate would now publish is read again although today's collection
        # no longer lists it; one that verification dismissed (ended / not a benefit) stays out.
        from benefit_monitor.cli import run
        from benefit_monitor.models import Benefit
        def stored(url):
            return Benefit(source='seoul',url=url,title='',summary='').id,{
                'source':'seoul','url':url,'model_status':'validated_draft','run_id':'a'*64,
                'auto_publish':{'publish':False,'reasons':['no_current_evidence']},'observed_at':(NOW-timedelta(days=5)).isoformat()}
        (keep_id,keep),(gone_id,gone)=stored('https://www.seoul.go.kr/news/7'),stored('https://www.seoul.go.kr/news/8')
        path=self.root/'cache/ai_review/state.json';path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps({'items':{keep_id:keep,gone_id:gone}}))
        (self.root/'cache/operational_state.json').write_text(json.dumps({'schema_version':1,'sources':{},'items':{
            gone_id:{'source':'seoul','first_seen_at':(NOW-timedelta(days=6)).isoformat(),
                     'ai_dismissed':{'reason':'ended','body_hash':'1'*64,'at':(NOW-timedelta(days=4)).isoformat()}}}}))
        incoming=self.root/'incoming.json';incoming.write_text('[]')
        # The stored run would publish on a fresh reread; a new answer is held (keeps this test off the record writer).
        verdict=lambda root,run,now,reread=False:{'publish':reread,'reasons':[] if reread else ['test'],'record':None}
        with patch('benefit_monitor.official_reader.network_open',side_effect=self.transport), \
             patch('benefit_monitor.ai_review.auto_decide',side_effect=verdict), \
             patch('benefit_monitor.ai_review.invoke',return_value={'status':'validated_draft','run_id':'b'*64}):
            run(self.root,incoming,online=True,now=NOW,ai_review=True,ai_execute=True)
        pages=[u for u in self.requests if not u.endswith('/robots.txt')]
        self.assertEqual(pages,['https://www.seoul.go.kr/news/7'])

    def test_held_contradicted_approved_item_is_researched_other_approved_items_are_not(self):
        # 2026-11-15: 24 human-approved items held as ai_contradicted since 11-10 were never read again.
        from benefit_monitor.ai_review import research_pool
        from benefit_monitor.models import Benefit
        def item(n,verified=True):
            return Benefit(source='seoul',url=f'https://www.seoul.go.kr/news/{n}',title=f'항목 {n}',summary='요약',
                           verified_at=NOW.isoformat() if verified else None)
        public,held,changed,dismissed,unverified=item(1),item(2),item(3),item(4),item(5,False)
        stamp=(NOW+timedelta(hours=1)).isoformat()
        records={held.id:{'hold_at':stamp,'hold_reason':'ai_contradicted'},
                 changed.id:{'hold_at':stamp,'hold_reason':'body_changed'},
                 dismissed.id:{'hold_at':stamp,'hold_reason':'ai_contradicted','ai_dismissed':{'reason':'ended'}}}
        listed_again={'source':'seoul','url':held.url,'title':held.title,'summary':held.summary}
        sources={'seoul':{}}
        pool,ids,researchable=research_pool([listed_again],[public,held,changed,dismissed,unverified],sources,records)
        self.assertEqual(ids,{held.id,unverified.id})
        self.assertEqual(sorted(c['url'] for c in pool),sorted([held.url,held.url,unverified.url]))
        self.assertFalse(researchable(public.data()))
        self.assertFalse(researchable(changed.data()))
        self.assertEqual(research_pool([],[held],{'seoul':{'ai_review':False}},records)[0],[])
        from dataclasses import replace
        over=replace(held,valid_until='2026-11-04')
        self.assertEqual(research_pool([],[over],sources,records,today='2026-11-04')[1],{held.id})
        self.assertEqual(research_pool([],[over],sources,records,today='2026-11-05')[1],set())

    def test_cli_researches_a_held_contradicted_approved_item(self):
        from benefit_monitor.cli import run
        from benefit_monitor.models import Benefit
        approved=dict(self.candidate,needs_recheck=False,verified_at=(NOW-timedelta(days=2)).isoformat(),
                      conditions='누구나 참여',evidence='공식 원문 확인',valid_until='2026-11-30',fee_status='free')
        cid=Benefit(source='seoul',url=approved['url'],title=approved['title'],summary=approved['summary']).id
        def go(records):
            self.requests.clear();cost_policy.reset(60)
            (self.root/'cache').mkdir(exist_ok=True)
            (self.root/'cache/operational_state.json').write_text(json.dumps({'schema_version':1,'sources':{},'items':records}))
            path=self.root/'incoming.json';path.write_text(json.dumps([approved]))
            with patch('benefit_monitor.official_reader.network_open',side_effect=self.transport), \
                 patch('benefit_monitor.ai_review.auto_decide',return_value={'publish':False,'reasons':['test'],'record':None}), \
                 patch('benefit_monitor.ai_review.invoke',return_value={'status':'validated_draft','run_id':'b'*64}) as model:
                report=run(self.root,path,online=True,now=NOW,ai_review=True,ai_execute=True)
            return model.call_count,report
        self.assertEqual(go({})[0],0)  # Public human-approved item: verification audits it, research does not.
        calls,report=go({cid:{'source':'seoul','first_seen_at':(NOW-timedelta(days=3)).isoformat(),
                              'hold_at':(NOW-timedelta(days=1)).isoformat(),'hold_reason':'ai_contradicted'}})
        self.assertEqual(calls,1)
        self.assertEqual([r['candidate_id'] for r in report['ai_review']['rows']],[cid])
        # The human record is still held: research never releases or edits it.
        state=json.loads((self.root/'cache/operational_state.json').read_text())['items'][cid]
        self.assertEqual(state['hold_reason'],'ai_contradicted')

    def test_image_only_event_sources_never_reach_paid_research(self):
        from benefit_monitor.cli import run
        self.config['sources'][0]['ai_review']=False
        (self.root/'sources.yaml').write_text(json.dumps(self.config))
        path=self.root/'incoming.json';path.write_text(json.dumps([self.candidate]))
        with patch('benefit_monitor.official_reader.network_open',side_effect=AssertionError('no body read')),patch('benefit_monitor.ai_review.invoke',side_effect=AssertionError('no model call')):
            report=run(self.root,path,online=True,now=NOW,ai_review=True,ai_execute=True)
        self.assertEqual(report['ai_review']['awaiting_api']+report['ai_review']['queued'],0)
        self.assertEqual(report['ai_review']['rows'],[])

    def test_ai_body_change_holds_previously_approved_facts(self):
        from benefit_monitor.cli import run
        approved=dict(self.candidate,needs_recheck=False,verified_at=NOW.isoformat(),valid_until='2026-11-30',evidence='테스트 승인 근거')
        path=self.root/'incoming.json';path.write_text(json.dumps([approved]))
        # Approved items are audited by verification (every 7 days), which reports a changed body.
        with patch('benefit_monitor.official_reader.network_open',side_effect=self.transport):
            run(self.root,path,online=True,now=NOW,ai_review=True,ai_max_verify=1)
            self.page=b'<html><main>Changed conditions and new eligibility require human review before release. All previous terms must be rechecked.</main></html>'
            report=run(self.root,path,online=True,now=NOW+timedelta(days=7,hours=1),ai_review=True,ai_max_verify=1)
        self.assertEqual(len(report['needs_recheck']),1)
        self.assertTrue(report['needs_recheck'][0]['needs_recheck'])
        self.assertEqual(report['review_queue'][0]['reason'],'body_changed')

    def test_interrupted_review_reuses_identical_input_instead_of_new_timestamp(self):
        with patch('benefit_monitor.official_reader.network_open',side_effect=self.transport),patch('benefit_monitor.ai_review.invoke',side_effect=SystemExit('interrupted')):
            with self.assertRaises(SystemExit):self.run_review()
        path=next((self.root/'.tools/ai-inputs').glob('*.json'));before=path.read_bytes()
        with patch('benefit_monitor.ai_review.invoke',return_value={'status':'rejected_draft','run_id':'e'*64}):
            self.run_review(now=NOW+timedelta(hours=1))
        self.assertEqual(path.read_bytes(),before)

    def test_identical_body_at_distinct_urls_keeps_source_metadata_separate(self):
        from benefit_monitor.official_reader import OfficialReader
        with patch('benefit_monitor.official_reader.network_open',side_effect=self.transport):
            first=OfficialReader(self.root,NOW).read(self.candidate)
            other=OfficialReader(self.root,NOW).read(dict(self.candidate,url='https://www.seoul.go.kr/news/2'))
            again=OfficialReader(self.root,NOW).read(self.candidate)
        self.assertEqual(first['final_url'],again['final_url'])
        self.assertNotEqual(first['final_url'],other['final_url'])

    def test_nested_runtime_uses_the_single_repository_api_ledger(self):
        from types import SimpleNamespace
        from benefit_monitor.ai_review import invoke
        observed=[]
        def process(args,**kwargs):
            observed.append((args,kwargs['cwd']))
            return SimpleNamespace(stdout=json.dumps({'status':'rejected_draft','run_id':'a'*64}))
        path=self.root/'staged.json';path.write_text('{}')
        with patch('benefit_monitor.ai_review.subprocess.run',side_effect=process):
            result=invoke(self.root,'research',path)
        self.assertEqual(result['status'],'rejected_draft')
        self.assertEqual(observed[0][0][observed[0][0].index('--root')+1],str(ROOT))
        self.assertEqual(Path(observed[0][1]),ROOT)

    def test_a_stop_before_any_result_keeps_a_short_cause(self):
        # 2026-11-27: the operations review stopped before any request and no cause was recorded anywhere.
        from types import SimpleNamespace
        from benefit_monitor.ai_review import invoke
        path=self.root/'staged.json';path.write_text('{}')
        cases=[(SimpleNamespace(stdout=json.dumps({'status':'stopped','reason':'ValueError: ops review input differs'}),stderr='',returncode=1),
                'ValueError: ops review input differs'),
               (SimpleNamespace(stdout=json.dumps({'status':'grammar_rejected'}),stderr='',returncode=1),'grammar_rejected'),
               (SimpleNamespace(stdout='',stderr='Traceback\n  File x\nKeyError: secret detail sk-ant-123',returncode=1),'exit_1:KeyError')]
        for proc,reason in cases:
            with patch('benefit_monitor.ai_review.subprocess.run',return_value=proc):
                self.assertEqual(invoke(self.root,'ops_review',path),{'status':'stopped_before_result','run_id':None,'reason':reason})

    def test_small_daily_limit_rotates_candidates_instead_of_starving_the_rest(self):
        from benefit_monitor.ai_review import review_candidates
        candidates=[self.candidate,dict(self.candidate,url='https://www.seoul.go.kr/news/2')]
        with patch('benefit_monitor.official_reader.network_open',side_effect=self.transport),patch('benefit_monitor.ai_review.invoke',return_value={'status':'rejected_draft','run_id':'f'*64}):
            first=review_candidates(self.root,candidates,NOW,1,True)
            second=review_candidates(self.root,candidates,NOW+timedelta(minutes=1),1,True)
        self.assertEqual(second['queued'],1)
        self.assertNotEqual(first['rows'][0]['candidate_id'],second['rows'][0]['candidate_id'])

    def test_runtime_paths_cannot_escape_the_current_repository(self):
        from benefit_monitor.official_reader import project_path
        with self.assertRaises(ValueError):project_path(ROOT.parent,'cache/ai_review/state.json')
        with self.assertRaises(ValueError):project_path(ROOT,'../outside.json')

    def test_runtime_fingerprint_tracks_the_actual_single_model_prompt(self):
        from benefit_monitor.ai_review import fingerprint
        self.assertEqual(fingerprint(self.root),fingerprint(ROOT))

    def test_http_error_stream_is_closed_before_persisted_cooldown(self):
        from urllib.error import HTTPError
        from benefit_monitor.official_reader import OfficialReader
        stream=io.BytesIO(b'denied')
        error=HTTPError(self.candidate['url'],403,'denied',{},stream)
        with patch('benefit_monitor.official_reader.network_open',side_effect=[Response(b'User-agent: *\nAllow: /'),error]):
            with self.assertRaises(HTTPError):OfficialReader(self.root,NOW).read(self.candidate)
        self.assertTrue(stream.closed)

    def test_collection_uses_configured_limit_and_research_gets_project_max(self):
        from benefit_monitor.cli import run
        config=dict(self.config,max_http_requests=75)
        config['sources']=[dict(config['sources'][0],feed_url='https://www.seoul.go.kr/feed')]
        (self.root/'sources.yaml').write_text(json.dumps(config))
        seen={}
        def collect(source):
            seen['collection']=cost_policy.budget.limit;return [self.candidate]
        def review(root,candidates,now,max_candidates,execute):
            seen['research']=cost_policy.budget.limit;seen['max']=max_candidates
            return dict(queued=0,rejected=0,awaiting_api=0,skipped_unchanged=0,changed_ids=[],failures=[],rows=[])
        with patch('benefit_monitor.cli.collect',side_effect=collect),patch('benefit_monitor.ai_review.review_candidates',side_effect=review):
            run(self.root,online=True,now=NOW,ai_review=True,ai_execute=False,ai_max_candidates=20)
        self.assertEqual(seen,{'collection':75,'research':100,'max':20})


if __name__=='__main__':unittest.main()
