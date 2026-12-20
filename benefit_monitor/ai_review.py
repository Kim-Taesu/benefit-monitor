"""Optional collection → change detection → model → private human-review queue."""
from datetime import datetime,timedelta
import hashlib
import json
import re
from pathlib import Path
import subprocess
import sys

from . import observability as obs
from . import cost_policy
from . import auto_publish
from . import auto_release
from .collectors.body import stable_text
from .cross_sources import allowed_domains, navigation_page, related_urls
from .models import Benefit
from .exhibition_review import SOURCES as EXHIBITIONS, fetch_detail
from .official_reader import OfficialReader, project_path
from .validation import official
from .store import load,save,lock


def fingerprint(_runtime_root):
    """Changes when what the research model is asked, or how its answer is read, changes.

    Until 2026-11-14 this hashed all of wire_format.py, so editing the grocery or festival schema
    re-researched benefit candidates, while the shared prompt footer and the task line (both sent
    to the model) were not covered. It now follows the research contract only."""
    from .claude_trial import contract_fingerprint
    root=Path(__file__).resolve().parents[1]
    draft_schema=(root/'docs/ai/schemas/research-extraction-v3.schema.json').read_bytes()
    return hashlib.sha256(contract_fingerprint(root,'research').encode()+b'\n'+draft_schema).hexdigest()


# The one-time bridge for the 2026-11-14 narrowing (LEGACY/BRIDGED_FINGERPRINT) was removed on 2026-11-25:
# the research contract changed (applicant and closure fields), so earlier answers are researched again
# within the daily limit.


def _signature(cid,hashes,prompt):
    return hashlib.sha256((cid+'\n'+hashes+'\n'+prompt).encode()).hexdigest()


def _signatures(cid,hashes,prompt,suffix=''):
    """Today's signature, and the set of stored signatures that mean the same input and contract."""
    signature=_signature(cid,hashes,prompt+suffix)
    return signature,{signature}




@obs.timed('extraction','model_invoke')
def invoke(root,kind,input_path,variant=None):
    """Only the existing CLI owns API credentials, reservations and response checks.

    variant: request settings for a manual measurement (variant_trial), or a regular pick's approved setting
    (pick_common.REGULAR_VARIANTS, 2026-11-25); other regular runs never pass it."""
    trial_root=Path(__file__).resolve().parents[1]
    input_path=project_path(root,Path(input_path).resolve())
    if not input_path.is_relative_to(trial_root):raise ValueError('AI input outside repository')
    proc=subprocess.run([sys.executable,'-m','benefit_monitor.claude_trial','run','--root',str(trial_root),
                         '--kind',kind,'--input',str(input_path)]+(['--variant',variant] if variant else []),
                        cwd=trial_root,capture_output=True,text=True)
    try:
        value=json.loads(proc.stdout)
        if value.get('status')=='credit_exhausted':return {'status':'credit_exhausted','run_id':None}
        if value.get('status') in ('validated_draft','rejected_draft'):
            return {k:value[k] for k in ('status','run_id')}
        if value.get('status')=='stopped' and isinstance(value.get('reason'),str):
            return {'status':'stopped_before_result','run_id':None,'reason':value['reason'][:200]}
        if isinstance(value.get('status'),str) and value['status'].startswith('grammar_'):
            return {'status':'stopped_before_result','run_id':None,'reason':value['status'][:40]}
    except (ValueError,KeyError,TypeError,AttributeError):
        pass
    # 2026-11-27: the CLI stopped with no JSON (an exception it does not catch) and the cause was invisible.
    # Only the exit code and the exception class name from stderr's last line; never the message.
    last=(getattr(proc,'stderr',None) or '').strip().splitlines()[-1:] or ['']
    match=re.match(r'([A-Za-z_][A-Za-z0-9_.]{0,60}(?:Error|Exception|Exit))\b',last[0])
    return {'status':'stopped_before_result','run_id':None,
            'reason':f'exit_{getattr(proc,"returncode",None)}'+(':'+match.group(1) if match else '')}


TRIAL_RUNS=Path(__file__).resolve().parents[1]/'.tools/claude-trial/live/runs'


@obs.timed('extraction','web_search')
def invoke_search(root,input_path):
    """Stage 1 follow-up search through the same credential-owning CLI. Returns status, provider URLs and searches."""
    trial_root=Path(__file__).resolve().parents[1]
    input_path=project_path(root,Path(input_path).resolve())
    if not input_path.is_relative_to(trial_root):raise ValueError('AI input outside repository')
    proc=subprocess.run([sys.executable,'-m','benefit_monitor.claude_trial','search','--root',str(trial_root),
                         '--input',str(input_path)],cwd=trial_root,capture_output=True,text=True)
    try:
        value=json.loads(proc.stdout)
        if value.get('status')=='search_done' and isinstance(value.get('urls'),list):
            rows=[r for r in value.get('rows') or [] if isinstance(r,dict) and isinstance(r.get('url'),str) and isinstance(r.get('title'),str)][:20]
            return {'status':'search_done','run_id':value.get('run_id'),'urls':[u for u in value['urls'] if isinstance(u,str)][:20],'rows':rows,
                    'searches':value.get('searches') if type(value.get('searches')) is int else 0}
        if value.get('status')=='credit_exhausted':return {'status':'credit_exhausted','urls':[],'searches':0}
        return {'status':'search_failed','urls':[],'searches':0,'reason':str(value.get('reason',''))[:120]}
    except (ValueError,KeyError,TypeError):
        return {'status':'search_failed','urls':[],'searches':0,'reason':'unreadable'}


def load_run(run_id):
    """Normalized v3 draft and host input that the trial CLI stored for a validated run."""
    if not isinstance(run_id,str) or not run_id or '/' in run_id or run_id.startswith('.'):raise ValueError('invalid run id')
    folder=TRIAL_RUNS/run_id
    if not folder.resolve().is_relative_to(TRIAL_RUNS.resolve()):raise ValueError('run path escapes trial root')
    return (json.loads((folder/'normalized-output.json').read_text()),json.loads((folder/'input.json').read_text()))


def auto_decide(root,run_id,now,reread=False):
    """Deterministic gate; any unreadable run, bad takedown file or gate error is held as a contract failure.

    reread=True: every page of the run was just read again with identical bytes (same signature),
    so its documents count as retrieved now."""
    hold={'publish':False,'reasons':['contract'],'record':None}
    try:
        takedowns=load(project_path(root,'cache/ai_publish/takedowns.json'),[])
        if not isinstance(takedowns,list):return hold
        draft,host=load_run(run_id)
        if reread:host={**host,'documents':[{**d,'retrieved_at':now.isoformat()} for d in host['documents']]}
        return auto_publish.decide(draft,host,now,[t for t in takedowns if isinstance(t,dict)])
    except Exception:
        # Never crash after a paid request; the private review row still exists.
        return hold


def _load_dict(path,now):
    """(dict, ok). A corrupt file must not crash after a paid call; it is moved aside for review."""
    try:
        value=load(path,{})
        if isinstance(value,dict):return value,True
    except (OSError,ValueError):
        pass
    auto_release.move_aside(path,now)
    return {},False


def _store_decision(root,cid,decision,row,now):
    approved_path=project_path(root,'cache/ai_publish/approved.json')
    decisions_path=project_path(root,'cache/ai_publish/decisions.json')
    approved,approved_ok=_load_dict(approved_path,now);decisions,_=_load_dict(decisions_path,now)
    decisions[cid]=dict(publish=decision['publish'],reasons=decision['reasons'],decided_at=now.isoformat(),
                        run_id=row['run_id'],signature=row['signature'])
    save(decisions_path,decisions)
    if not approved_ok:
        # Never write a list holding only this decision: drop the restore lease so save_ai refuses to
        # upload until the next restore, and keep the decision row only (the item is not published).
        project_path(root,'cache/ai_publish/remote.json').unlink(missing_ok=True)
        return
    # decided_at orders concurrent writers: a newer decision replaces an older withdrawn version.
    if decision['publish']:approved[cid]={**decision['record'],'decided_at':now.isoformat()}
    else:approved.pop(cid,None)
    save(approved_path,approved)


def _withdraw_if_changed(root,cid,body_hash,now):
    """An auto-published page whose original body changed or is gone is withdrawn at once,
    whatever the model then returns (rejected, stopped or credit exhausted). Never on doubt about the file."""
    path=project_path(root,auto_release.APPROVED)
    approved,ok=auto_release._read(path)
    if not ok or not isinstance(approved,dict) or not isinstance(approved.get(cid),dict):return
    review=approved[cid].get('review')
    if not isinstance(review,dict):return
    baseline=review.get('original_body_hash') or next(
        (d.get('body_hash') for d in review.get('documents',[]) if isinstance(d,dict) and d.get('url')==approved[cid].get('url')),None)
    if body_hash is not None and body_hash==baseline:return
    # Saved in every case: a withdrawal, or the record moved to the hash without the view counter.
    auto_release.mark_checked(approved,cid,body_hash,now,root=root)
    save(path,approved)


def _gone(error):
    from urllib.error import HTTPError
    from .operations import GONE_CODES
    if not isinstance(error,HTTPError):return False
    error.close()
    return error.code in GONE_CODES and not str(error.url or error.filename or '').endswith('/robots.txt')


def _related_docs(reader,cid,candidate,doc,peers,failures):
    domains=allowed_domains(reader.sources)
    docs,seen=[],{doc['body_hash']}
    for url in related_urls(doc,candidate,peers,domains):
        source=next((sid for sid,s in reader.sources.items() if official(url,s['domains'])),None)
        if source is None:continue
        try:other=reader.read({'source':source,'url':url,'title':''},cooldown_on_failure=False)
        except Exception as error:
            failures.append({'candidate_id':cid,'code':'related_fetch_failed','url':url,'error_type':type(error).__name__})
            if isinstance(error,RuntimeError):break
            continue
        if other['body_hash'] in seen:continue
        seen.add(other['body_hash']);docs.append(other)
    return docs


# Daily paid research limit (approved 2026-11-10: 20 -> 40; the monthly USD cap still decides spend).
MAX_RESEARCH=40
# How long a row that left the listing is still brought back by stored_candidates.
STORED_DAYS=30


def _navigation(index,document):
    """A related document that related_urls no longer picks (home, login or copyright page, 2026-11-19)."""
    return index>0 and navigation_page(document.get('final_url') or document.get('requested_url') or '')


def _stored_pages(root,row,drop_navigation=False):
    """Hashes of the pages a stored row was researched from, own page first, view counters dropped
    (rows stored before 2026-11-14 hold bodies with them). None when the input cannot be read."""
    try:
        documents=load(project_path(root,row['input_file']),None)['documents']
        return [hashlib.sha256(stable_text(d['body']).encode()).hexdigest() for i,d in enumerate(documents)
                if not (drop_navigation and _navigation(i,d))]
    except Exception:
        return None


def _stored_navigation_hashes(root,row):
    """Signature hashes of the home pages a stored row's input still holds ([] when none or unreadable)."""
    try:
        documents=load(project_path(root,row['input_file']),None)['documents']
        return [d['body_hash'] for i,d in enumerate(documents) if _navigation(i,d)]
    except Exception:
        return []


def _rebase(record,docs):
    """A record decided again from a stored run names today's page hashes, so the daily body check
    compares it with what the reader returns now."""
    today={d.get('final_url') or d['requested_url']:d['body_hash'] for d in docs}
    review=record['review']
    documents=[dict(d,body_hash=today.get(d.get('url'),d['body_hash'])) for d in review['documents']]
    return {**record,'review':{**review,'documents':documents,
                               'original_body_hash':today.get(record['url'],review['original_body_hash']),
                               'document_count':len({d['body_hash'] for d in documents})}}


def _ready(root,row,now):
    """A held, validated draft that the current gate would publish once its pages are read again."""
    return (row.get('model_status')=='validated_draft' and bool(row.get('run_id'))
            and not (row.get('auto_publish') or {}).get('publish')
            and auto_decide(root,row['run_id'],now,reread=True)['publish'])


def research_pool(incoming,explicit_items,sources,records,today=''):
    """Candidates that may go to paid research today.

    Sources whose details hold conditions only in images are left out, and so are candidates that
    verification confirmed ended or not a benefit. Human-approved items are audited by verification
    instead, with one exception (approved 2026-11-15): an approved item that verification holds as
    ai_contradicted is no longer public and nobody re-reads it, so it is researched like any other
    candidate. The human record stays held and is not edited; only the deterministic auto-publish
    gate can show the page again, from the official text read now. An item whose stored end date
    (today: YYYY-MM-DD) has passed is not worth a call."""
    def cid(c):
        return Benefit(**{k:v for k,v in c.items() if k in Benefit.__dataclass_fields__}).id
    held={i.id for i in explicit_items if i.verified_at and (records.get(i.id) or {}).get('hold_at')
          and records[i.id].get('hold_reason')=='ai_contradicted' and not (i.valid_until and i.valid_until<today)}
    approved={i.id for i in explicit_items if i.verified_at}-held
    def researchable(c):
        return (sources.get(c['source'],{}).get('ai_review',True) and cid(c) not in approved
                and not (records.get(cid(c)) or {}).get('ai_dismissed'))
    pool=[c for c in incoming+[i.data() for i in explicit_items if not i.verified_at or i.id in held] if researchable(c)]
    return pool,{cid(c) for c in pool},researchable


def stored_candidates(root,now,present):
    """Candidates today's collection no longer lists but that still have something to settle
    (approved 2026-11-14): withdrawn auto-published records, and held drafts the current gate would
    publish once re-read. Local checks only. Rows older than STORED_DAYS are left alone; the caller
    applies the same filters as for collected candidates (human-approved, dismissed, source policy)."""
    root=Path(root).resolve()
    def recent(stamp):
        try:return timedelta(0)<=now-datetime.fromisoformat(stamp)<=timedelta(days=STORED_DAYS)
        except (TypeError,ValueError):return False
    def entry(source,url,title):
        return {'source':source,'url':url,'title':title,'summary':''}
    out,seen=[],set(present)
    try:approved=load(project_path(root,'cache/ai_publish/approved.json'),{})
    except (OSError,ValueError):approved={}
    for cid,record in (approved.items() if isinstance(approved,dict) else ()):
        if (cid not in seen and isinstance(record,dict) and record.get('recheck_priority') and recent(record.get('withdrawn_at'))
                and isinstance(record.get('source'),str) and isinstance(record.get('url'),str)):
            seen.add(cid);out.append(entry(record['source'],record['url'],str(record.get('title') or '')))
    try:rows=load(project_path(root,'cache/ai_review/state.json'),{'items':{}})['items']
    except (OSError,ValueError,KeyError,TypeError):rows={}
    for cid,row in rows.items():
        if cid in seen or not isinstance(row,dict) or not recent(row.get('observed_at')) or not _ready(root,row,now):continue
        try:title=load(project_path(root,row['input_file']),None)['candidates'][0]['title']
        except Exception:title=''
        if isinstance(row.get('source'),str) and isinstance(row.get('url'),str):
            seen.add(cid);out.append(entry(row['source'],row['url'],str(title or '')))
    return out


def review_candidates(root,candidates,now,max_candidates=2,execute=False,investigate=False):
    # Stage 1 follow-up search (2026-11-20): one shared state per review run, only with investigation on.
    search_state={'off':False} if investigate else None
    root=Path(root).resolve()
    if type(investigate) is not bool:raise ValueError('investigate must be boolean')
    if type(max_candidates) is not int or not 1<=max_candidates<=MAX_RESEARCH:raise ValueError('candidate limit 1..'+str(MAX_RESEARCH))
    project_path(root,'cache/ai_review')
    result=dict(queued=0,rejected=0,awaiting_api=0,skipped_unchanged=0,changed_ids=[],failures=[],rows=[],
                api_spend_requested=execute,cost_scope='cost_policy는 공식 HTTP 수집만 기록. Claude는 별도 누적 원장에 기록.')
    unique={Benefit(**{k:v for k,v in c.items() if k in Benefit.__dataclass_fields__}).id:c for c in candidates}
    with lock(project_path(root,'cache/ai_review/.lock')):
        state=load(project_path(root,'cache/ai_review/state.json'),{'items':{}})
        reader=OfficialReader(root,now)
        prompt=fingerprint(root)
        # Auto-published records withdrawn by the daily body check are researched first.
        try:withdrawn={k for k,r in load(project_path(root,'cache/ai_publish/approved.json'),{}).items()
                       if isinstance(r,dict) and r.get('recheck_priority')}
        except (OSError,ValueError,AttributeError):withdrawn=set()
        # Approved 2026-11-13: a held draft that the current gate would publish once its pages are
        # read again unchanged goes next (local check only, no model call), so gate fixes are not
        # stuck behind the oldest-checked rotation.
        ready={cid for cid in unique if cid not in withdrawn and _ready(root,state['items'].get(cid,{}),now)}
        # Approved 2026-12-01: discovery-search leads go first among equally (never) checked candidates. They came after
        # the widened district listing, whose new candidates used the day's research before any lead was read.
        from .discovery_search import SUMMARY as DISCOVERED
        def priority(pair):
            cid, candidate = pair
            checked = state['items'].get(cid, {}).get('last_checked_at', '')
            return (cid not in withdrawn, cid not in ready, checked, candidate.get('summary') != DISCOVERED,
                    not checked and candidate['source'] not in EXHIBITIONS)

        ordered = sorted(unique.items(), key=priority)
        result['exhibition_order'] = {cid: rank for rank, (cid, candidate) in enumerate(ordered, 1)
                                      if candidate['source'] in EXHIBITIONS}
        # Only model requests count toward max_candidates; unchanged skips and fetch failures do not
        # (2026-11-10). The run's public HTTP budget still ends the loop.
        # 공유누리 candidates: one OpenAPI detail call per 50 before the loop reads them (approved 2026-12-08).
        reader.prefetch_eshare([c.get('url','') for _,c in ordered])
        attempted=0
        today=now.date().isoformat()
        for cid,candidate in ordered:
            if attempted >= max_candidates or cost_policy.budget.used >= cost_policy.budget.limit:
                result['stopped'] = 'research_limit' if attempted >= max_candidates else 'http_limit'
                break
            active_investigation=investigate and bool(re.search(r'나들이|축제|전시|공연|문화|체험|공원',candidate.get('title','')+' '+candidate.get('summary','')))
            reader.request_budget=cost_policy.RequestBudget(12) if active_investigation else None
            previous_checked=state['items'].get(cid,{}).get('last_checked_at','')
            state['items'].setdefault(cid,{})['last_checked_at']=now.isoformat()
            try:doc=reader.read(candidate)
            except Exception as error:
                result['failures'].append({'candidate_id':cid,'code':'official_fetch_failed','error_type':type(error).__name__,'fetch_detail':fetch_detail(error)})
                if _gone(error):_withdraw_if_changed(root,cid,None,now)
                continue
            _withdraw_if_changed(root,cid,doc['body_hash'],now)
            peers=[c for pid,c in unique.items() if pid!=cid]
            domains=allowed_domains(reader.sources)
            unverified=[u for u in doc.get('links') or [] if not official(u,domains)][:10]
            if active_investigation:
                from . import investigation
                docs=[doc]
                try:
                    urls=state['items'][cid].get('investigation_urls',[])
                    if not isinstance(urls,list) or len(urls)>3:raise ValueError('invalid stored investigation links')
                    for url in urls:
                        source=next((sid for sid,s in reader.sources.items() if s.get('ai_review') is not False and official(url,s['domains'])),None)
                        if source is None:raise ValueError('unapproved stored investigation URL')
                        docs.append(reader.read({'source':source,'url':url,'title':''}))
                except Exception as error:
                    result['failures'].append({'candidate_id':cid,'code':'investigation_reread_failed',
                                               'fetch_detail':fetch_detail(error)})
                    continue
                suffix='\n'+investigation.fingerprint()
            else:
                docs=[doc]+_related_docs(reader,cid,candidate,doc,peers,result['failures'])
                docs=[{**d,'links':[]} for d in docs]
                suffix=''
            hashes=','.join(sorted(d['body_hash'] for d in docs))
            signature,equivalent=_signatures(cid,hashes,prompt,suffix)
            previous=state['items'].get(cid,{})
            # A row researched with a home page that is no longer read (2026-11-19) keeps its signature
            # when every page still read is identical: today's hashes plus the stored home page hashes.
            dropped=[] if active_investigation or not previous.get('input_file') else _stored_navigation_hashes(root,previous)
            if dropped:
                equivalent|=_signatures(cid,','.join(sorted([d['body_hash'] for d in docs]+dropped)),prompt,suffix)[1]
            same_signature=previous.get('signature') in equivalent
            # The signature also covers the prompt. The pages themselves are compared separately, from
            # the stored input, so a prompt change (or the 2026-11-14 hashing change) is not a page change.
            stored=(None if same_signature or not previous.get('input_file')
                    else _stored_pages(root,previous,drop_navigation=not active_investigation))
            same_pages=same_signature or (stored is not None and sorted(stored)==sorted(d['body_hash'] for d in docs))
            if previous.get('body_hash') and (stored[0] if stored else previous['body_hash'])!=doc['body_hash']:
                result['changed_ids'].append(cid)
            # A rejected answer gets one more try on a later day (same input); then it waits for a body change.
            retry=(not previous.get('investigation_file') and previous.get('model_status')=='rejected_draft' and previous.get('attempts',1)<2
                   and previous_checked[:10]<today)
            validated=previous.get('model_status')=='validated_draft' and bool(previous.get('run_id'))
            settled=same_signature and previous.get('model_status') in ('validated_draft','rejected_draft','stopped_before_result') and not retry
            if settled or (same_pages and validated):
                # Approved 2026-11-12: a held draft with byte-identical pages is decided again by the
                # current gate without a model call, so gate fixes reach items already researched.
                # Approved 2026-11-14: the same holds when only the prompt changed since that answer.
                # A withdrawn record counts as not published: with its pages back as researched,
                # the stored answer is decided again and can return without a model call.
                published=bool((previous.get('auto_publish') or {}).get('publish')) and cid not in withdrawn
                if validated and not published and previous.get('investigation_status','sufficient_evidence')=='sufficient_evidence':
                    decision=auto_decide(root,previous['run_id'],now,reread=True)
                    # A missing or unreadable stored run (contract) keeps the earlier decision as it was.
                    if decision['reasons']!=['contract'] and (
                            decision['publish'] or decision['reasons']!=(previous.get('auto_publish') or {}).get('reasons')):
                        if decision['publish'] and decision.get('record'):decision={**decision,'record':_rebase(decision['record'],docs)}
                        _store_decision(root,cid,decision,previous,now)
                        state['items'][cid]['auto_publish']={'publish':decision['publish'],'reasons':decision['reasons']}
                        result['auto_published']=result.get('auto_published',0)+decision['publish']
                        published=decision['publish']
                # Only the prompt changed and the draft is still held: the new prompt gets its try below.
                if settled or published:
                    result['skipped_unchanged']+=1
                    result['rows'].append({'candidate_id':cid,'status':'unchanged','review_file':previous['review_file']})
                    continue
            host=dict(schema_version='research-input-v1',mode='api_agent',synthetic=False,now=now.isoformat(),
                      output_schema_version='research-draft-v1',budget={'http_remaining':max(0,cost_policy.budget.limit-cost_policy.budget.used),'llm_api_remaining':1},
                      candidates=[dict(candidate_id=cid,source_id=candidate['source'],title=candidate['title'],document_ids=[d['id'] for d in docs],
                                       research_reason='공식 원문 여러 곳을 대조해 전체 조건·요약/상세 차이·비용·기간·선정·미확인을 v3로 추출. 사실/공개 승인은 사람 검토.')],documents=docs,unverified_links=unverified)
            investigation_result=None
            if active_investigation:
                investigation_result=investigation.run(root,host,reader,now,execute=execute,max_requests=max_candidates-attempted,search_state=search_state)
                host=investigation_result['host'];docs=host['documents'];input_path=investigation_result['input_path']
                model=investigation_result['model'];attempted+=max(1,investigation_result['report']['model_calls'])
                hashes=','.join(sorted(d['body_hash'] for d in docs))
                signature,equivalent=_signatures(cid,hashes,prompt,suffix)
            else:
                input_path=project_path(root,'.tools/ai-inputs/'+signature+'.json')
                if input_path.exists():
                    existing=load(input_path,None)
                    if (len(existing['candidates'])!=1 or existing['candidates'][0]['candidate_id']!=cid
                            or [(d['id'],d['body_hash'],d['body']) for d in existing['documents']]
                            !=[(d['id'],d['body_hash'],d['body']) for d in docs]):
                        raise ValueError('staged AI input changed; manual review required')
                    host=existing
                else:
                    save(input_path,host)
                model=invoke(root,'research',input_path) if execute else {'status':'awaiting_api_authorization','run_id':None}
                attempted+=1
            if model['status']=='credit_exhausted':
                # Stop the day's remaining paid research; keep results already received and retry this one later.
                result['credit_exhausted']=True
                if not investigation_result:
                    state['items'][cid].pop('last_checked_at',None)
                    break
            review_file='cache/ai_review/queue/'+signature+'.json'
            row=dict(candidate_id=cid,source=candidate['source'],url=candidate['url'],body_hash=doc['body_hash'],signature=signature,
                     input_file=str(input_path.relative_to(root)),model_status=model['status'],run_id=model['run_id'],
                     review_status='pending_human_review',publication_approved=False,observed_at=now.isoformat())
            if investigation_result:
                row['investigation_urls']=[d['requested_url'] for d in docs[1:]]
                row['investigation_file']=investigation_result['report_file']
                row['investigation_status']=investigation_result['report']['status']
                if candidate['source'] in EXHIBITIONS:
                    row['missing_fields'] = investigation_result['report'].get('missing_fields', [])
            if model['status']=='validated_draft':
                decision=auto_decide(root,model['run_id'],now)
                if investigation_result and investigation_result['report']['status']!='sufficient_evidence':
                    decision={'publish':False,'reasons':['investigation_'+investigation_result['report']['status']],'record':None}
                row['auto_publish']={'publish':decision['publish'],'reasons':decision['reasons']}
                _store_decision(root,cid,decision,row,now)
                result['auto_published']=result.get('auto_published',0)+decision['publish']
            save(project_path(root,review_file),row)
            attempts=previous.get('attempts',1)+1 if previous.get('signature') in equivalent else 1
            state['items'][cid]={**row,'review_file':review_file,'last_checked_at':now.isoformat(),'attempts':attempts}
            result['queued']+=1
            result['rejected']+=model['status']=='rejected_draft'
            result['awaiting_api']+=model['status']=='awaiting_api_authorization'
            result['rows'].append({'candidate_id':cid,'status':model['status'],'review_file':review_file,**({'investigation_status':row['investigation_status']} if investigation_result else {})})
            if model['status']=='credit_exhausted':break
        save(project_path(root,'cache/ai_review/state.json'),state)
    return result
