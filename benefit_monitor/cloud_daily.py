"""Trusted Actions orchestration with durable admission before paid work."""
import argparse
import base64
from datetime import datetime
import json
import os
from pathlib import Path
import re
from urllib.request import Request
from urllib.error import HTTPError,URLError

from .age_state import AgeState,runtime_headroom
from .ai_daily import daily
from .briefing import SEOUL
from .ai_providers import provider_for, selected_model
from .claude_trial import AIClient, configured_key, network_open
from .cost_policy import AI_SNAPSHOT_HTTP_LIMIT, GENERAL_HTTP_LIMIT
from .cloud_state import CloudSession,GitHubStateStore,REPOSITORY,BUDGET,snapshot_digest
from . import auto_release,runtime_retention
from . import collection_snapshot,exhibition_review,pipeline_timing,subscription_pick
from .mirror import AI_BASE,run as mirror,restore as restore_mirror,restore_ai,save_ai,lease as public_file_lease
from .public_snapshot import validate
from .wire_format import research_wire_schema
from .store import load,save
from .trial_budget import TrialBudget
from scripts.install_age import safe_path


def trusted_environment():
    if (os.environ.get('BENEFIT_AI_CLOUD')!='1' or os.environ.get('GITHUB_ACTIONS')!='true'
            or os.environ.get('GITHUB_REPOSITORY')!=REPOSITORY
            or os.environ.get('GITHUB_EVENT_NAME') not in ('schedule','workflow_dispatch','workflow_run')):
        raise ValueError('trusted Actions environment required')


def actions_request(store,path,method='POST',body=None):
    # Callers supply only fixed workflow endpoints; never follow redirects.
    if path not in ('actions/workflows/ai-daily.yml/disable','actions/workflows/briefing-pages.yml/dispatches'):
        raise ValueError('unapproved workflow action')
    raw=json.dumps(body).encode() if body is not None else None
    request=Request('https://api.github.com/repos/'+REPOSITORY+'/'+path,data=raw,method=method,
                    headers={'Authorization':'Bearer '+store.token,'Accept':'application/vnd.github+json',
                             'Content-Type':'application/json','User-Agent':'BenefitMonitor-AI-Cloud/1.0'})
    try:
        with store.opener(request) as response:response.read(1024)
    except HTTPError as error:
        code=error.code;error.close();raise ValueError('workflow action failed: http_'+str(code)) from None
    except (OSError,URLError):raise ValueError('workflow action unavailable') from None


def disable_workflow(store):
    try:actions_request(store,'actions/workflows/ai-daily.yml/disable',method='PUT')
    except ValueError:return False  # Admission gates remain authoritative.
    return True


# GitHub delayed the 01:00 KST briefing schedule 5.8-10.7h and dropped it on 2026-11-04.
FALLBACK_REFRESH_HOUR=10
ATTENTION={'completed_with_provider_failure','probe_rejected','credit_exhausted','runtime_too_large'}
# Per-day paid request limits: verification 40, research 40 (2026-11-10), topic 1, grocery pick 1,
# health-programme sentences 10 (2026-11-11), festival pick 1, benefit pick 1 (2026-11-14), 청약 pick 1 (2026-11-18),
# grammar probes (one per new schema), request-setting measurement 4 (festival and benefit x 2
# variants, bounded days; variant_trial).
MAX_DAILY_RESEARCH=40
MAX_DAILY_VERIFY=40
STATUS_FILE='cache/ai_daily/status.json'


def write_ai_status(root,state,day,now):
    """Public run status; last_success_day carries over until the next ok run."""
    path=safe_path(root,STATUS_FILE)
    previous=load(path,{})
    last=day if state=='ok' else previous.get('last_success_day')
    save(path,{'state':state,'last_success_day':last,'updated_at':now.isoformat()})


def upload_ai_status(root,store):
    """Best effort copy to briefing-data ai-status.json (admin page); never masks the run result."""
    try:
        status=auto_release.load_status(root)
        if status is None:return False
        try:sha=store._api('contents/ai-status.json?ref=briefing-data').get('sha')
        except ValueError:sha=None  # Not created yet.
        body={'message':'Update AI run status','branch':'briefing-data',
              'content':base64.b64encode((json.dumps(status,ensure_ascii=False)+'\n').encode()).decode()}
        if sha:body['sha']=sha
        store._api('contents/ai-status.json',body)
        return True
    except Exception:
        return False


def upload_grocery_pick(root,store):
    """Best effort copy of today's grocery pick to briefing-data so collection-only runs keep the AI text."""
    try:
        pick=load(safe_path(root,'cache/grocery_pick/pick.json'),None)
        if not isinstance(pick,dict):return False
        try:sha=store._api('contents/ai-grocery-pick.json?ref=briefing-data').get('sha')
        except ValueError:sha=None  # Not created yet.
        body={'message':'Update AI grocery pick','branch':'briefing-data',
              'content':base64.b64encode((json.dumps(pick,ensure_ascii=False,indent=2)+'\n').encode()).decode()}
        if sha:body['sha']=sha
        store._api('contents/ai-grocery-pick.json',body)
        return True
    except Exception:
        return False


from .tab_picks import TAB_PICKS as _PICKS
TAB_PICKS=tuple((p.local,p.remote,f'Update AI {p.name} pick') for p in _PICKS)


def pick_report(result):
    """Why today's festival, benefit and 청약 cards are AI or rule text: source, model status and error codes only."""
    report={}
    for name in (p.name for p in _PICKS):
        row=result.get(name) if isinstance(result.get(name),dict) else {}
        model=row.get('model') if isinstance(row.get('model'),dict) else {}
        report[name]={'status':row.get('status'),'source':row.get('source'),'model':model.get('status'),
                      'errors':row.get('errors') or [],'detail':row.get('detail') or []}
    return report


def upload_tab_picks(root,store):
    """Best effort copy of today's festival and benefit picks (2026-11-14) to briefing-data, so collection-only
    runs keep the AI text. Returns the names written; a failure skips that file and never raises."""
    written=[]
    for local,name,message in TAB_PICKS:
        try:
            pick=load(safe_path(root,local),None)
            if not isinstance(pick,dict):continue
            try:sha=store._api(f'contents/{name}?ref=briefing-data').get('sha')
            except ValueError:sha=None  # Not created yet.
            body={'message':message,'branch':'briefing-data',
                  'content':base64.b64encode((json.dumps(pick,ensure_ascii=False,indent=2)+'\n').encode()).decode()}
            if sha:body['sha']=sha
            store._api(f'contents/{name}',body)
            written.append(name)
        except Exception:
            continue
    return written


def upload_tab_checks(root,store):
    """Best effort copy of today's public stage 2 rows (2026-11-20) to briefing-data for collection-only runs."""
    try:
        from .tab_checks import PUBLIC
        checks=load(safe_path(root,PUBLIC),None)
        if not isinstance(checks,dict):return False
        try:sha=store._api('contents/ai-tab-checks.json?ref=briefing-data').get('sha')
        except ValueError:sha=None  # Not created yet.
        body={'message':'Update AI tab checks','branch':'briefing-data',
              'content':base64.b64encode((json.dumps(checks,ensure_ascii=False,indent=2)+'\n').encode()).decode()}
        if sha:body['sha']=sha
        store._api('contents/ai-tab-checks.json',body)
        return True
    except Exception:
        return False


def upload_health_notes(root,store):
    """Best effort copy of the public AI health sentences to briefing-data so collection-only runs keep them."""
    try:
        from .health_notes import PUBLIC
        notes=load(safe_path(root,PUBLIC),None)
        if not isinstance(notes,list):return False
        try:sha=store._api('contents/ai-health-notes.json?ref=briefing-data').get('sha')
        except ValueError:sha=None  # Not created yet.
        body={'message':'Update AI health notes','branch':'briefing-data',
              'content':base64.b64encode((json.dumps(notes,ensure_ascii=False,indent=2)+'\n').encode()).decode()}
        if sha:body['sha']=sha
        store._api('contents/ai-health-notes.json',body)
        return True
    except Exception:
        return False


def todays_refresh(store,now):
    """Collecting briefing runs created today (schedule or manual dispatch; push runs only deploy)."""
    rows=[]
    for event in ('schedule','workflow_dispatch'):
        data=store._api('actions/workflows/briefing-pages.yml/runs?event='+event+'&branch=main&per_page=20')
        rows+=[row for row in data['workflow_runs']
               if datetime.fromisoformat(row['created_at']).astimezone(SEOUL).date()==now.date()]
    if not rows:return 'missing'
    if any(row['status']!='completed' for row in rows):return 'running'
    return 'ready' if any(row.get('conclusion')=='success' for row in rows) else 'failed'


def dispatch_refresh(store):
    actions_request(store,'actions/workflows/briefing-pages.yml/dispatches',body={'ref':'main'})


def runner_environment(store):
    env={k:os.environ[k] for k in ('PATH','HOME','LANG','LC_ALL','TMPDIR') if k in os.environ}
    env.update(GH_TOKEN=store.token,GH_HOST='github.com',GH_NO_UPDATE_NOTIFIER='1')
    return env


def restore_public(root,store,now):
    # The preceding free run may have observed newer holds than the AI archive.
    sha=restore_mirror(root,REPOSITORY,now=now,env=runner_environment(store))
    if not isinstance(sha,str) or not re.fullmatch('[0-9a-f]{40}',sha):raise ValueError('initial public file lease required')
    # Approvals packed in the encrypted runtime may not have reached briefing-data (a failed save).
    # Three-way merge: the common base is the remote copy the previous run restored (also packed);
    # without it the base is empty, so an empty or older pack can never delete remote approvals.
    path=safe_path(root,auto_release.APPROVED)
    def packed(relative,key=None):
        """(dict, ok): {} only for a genuinely absent file; unreadable or wrong shape is not ok."""
        target=safe_path(root,relative)
        if not target.exists():return {},True
        try:value=load(target,None)
        except (OSError,ValueError):return None,False
        value=value.get(key) if key and isinstance(value,dict) else value
        return (value,True) if isinstance(value,dict) else (None,False)
    local,local_ok=packed(auto_release.APPROVED);base,base_ok=packed(AI_BASE,'approved')
    if not restore_ai(root,REPOSITORY,env=runner_environment(store)):
        raise ValueError('AI approval list restore failed; stop before any paid call')
    if local_ok and base_ok:
        remote=load(path,{})
        merged=auto_release.merge_approved(base,local,remote)
        if merged!=remote:auto_release.save_approved(root,merged)
    else:
        # An unreadable pack or base could wipe or resurrect records: keep the restored remote copy.
        save(safe_path(root,'cache/ai_publish/restore-note.json'),
             {'skipped_merge_at':now.isoformat(),'packed_ok':local_ok,'base_ok':base_ok})
    return sha


def runtime_room(root,now):
    """Prune old private artifacts, then None if today's run still fits the encrypted state limits.

    Checked before any paid call so a state that could not be saved afterwards never spends money."""
    retention=runtime_retention.prune(root,now)
    reason=runtime_headroom(root)
    return None if reason is None else {'status':'runtime_too_large','reason':reason,'retention':retention}


def publish_snapshot(root,store,now,key,*,expected_sha,crawl=None):
    if not isinstance(expected_sha,str) or not re.fullmatch('[0-9a-f]{40}',expected_sha):raise ValueError('initial public file lease required')
    code=os.environ.get('GITHUB_SHA','')
    if os.environ.get('GITHUB_REF')!='refs/heads/main' or not re.fullmatch('[0-9a-f]{40}',code):
        raise ValueError('main code revision required for public delivery')
    meta=store._api('')
    if meta.get('private') is not False or meta.get('full_name')!=REPOSITORY:raise ValueError('personal public repository required')
    data=load(safe_path(root,'delivery/public/briefing.json'),{})
    status=auto_release.load_status(root)  # Written for this run just before; the export holds the older one.
    if status and isinstance(data,dict):data['ai_status']=status
    clean=validate(root,data,now)
    if crawl:
        # Today's crawl (GitHub step records) plus this AI run; the deploy adds the publication time.
        finished=datetime.now(SEOUL)
        timing=pipeline_timing.sanitize(dict(crawl,ai_started_at=now.isoformat(),ai_finished_at=finished.isoformat()),finished)
        if timing:clean['pipeline_timing']=timing
    content=(json.dumps(clean,ensure_ascii=False,indent=2)+'\n').encode()
    if key.encode() in content or b'AGE-SECRET-KEY-' in content:raise ValueError('credential in public payload')
    env=runner_environment(store)
    if public_file_lease(REPOSITORY,env)!=expected_sha:raise ValueError('public snapshot changed during AI run; preserve the newer export')
    # The approval list goes first so the snapshot commit carries the records its items were checked against.
    local={cid:auto_release.public_record(r) for cid,r in auto_release.load(root)[0].items() if isinstance(r,dict)}
    if save_ai(root,REPOSITORY,env=env)!=local:
        # Merged with a concurrent writer: this snapshot no longer matches; the next collection publishes it.
        return {'status':'ai_approval_merged_deferred'}
    upload_health_notes(root,store);upload_grocery_pick(root,store);upload_tab_picks(root,store);upload_tab_checks(root,store)
    commit=mirror(root,REPOSITORY,env=runner_environment(store),content=content,expected_sha=expected_sha)
    if not isinstance(commit,str) or not re.fullmatch('[0-9a-f]{40}',commit):raise ValueError('immutable snapshot commit required')
    actions_request(store,'actions/workflows/briefing-pages.yml/dispatches',body={'ref':'main','inputs':{
        'deploy_approved_snapshot':'true','snapshot_commit':commit,'expected_code_sha':code}})
    from .ai_usage import pick_visibility
    return {'status':'dispatched_not_yet_verified','snapshot_commit':commit,'code_sha':code,'ref':'main',
            'pick_visibility':pick_visibility(clean, now.astimezone(SEOUL).date().isoformat())}


def day_review(root,store,now,start,visibility=None,snapshot=None):
    """After the day's paid work (2026-11-24): the AI operations review of the published page (one paid request,
    phase F 2026-11-25, report only), per-kind usage and cost to briefing-data ai-usage.json, and the gate corpus
    extended and replayed with the current code. Codes, counts and quotes of public text only; never fails the day.
    `start` is the ledger length before the day, so the review's own request is counted too."""
    from . import ai_usage,gate_corpus,ops_review,model_comparison
    runs=safe_path(root,'.tools/claude-trial/live/runs')
    try:review=ops_review.refresh_from_delivery(root,now,execute=True)
    except Exception as error:review={'status':'failed','reason':type(error).__name__}
    measurements = None
    try:
        rows = TrialBudget(safe_path(root,BUDGET)).summary()['requests'][start:]
        if any(row.get('model') != selected_model() for row in rows):
            raise ValueError('unexpected model in daily ledger slice')
        kinds = ai_usage.summarize(rows, runs)
    except Exception:
        kinds = {}
    if kinds:
        try:
            measurements = model_comparison.metrics(rows, runs)
        except Exception:
            print('::warning::AI validation metrics unavailable')
    for kind, shown in (visibility or {}).items():
        if kind in kinds:
            kinds[kind]['shown'] = shown
    try:corpus=gate_corpus.daily(store,runs,now,os.environ.get('GITHUB_SHA',''))
    except Exception as error:corpus={'status':'failed','reason':type(error).__name__}
    runtime=runtime_report(root)
    # 2026-11-30: where discovery leads stop, in the Actions summary only (not in the public ai-usage.json).
    try:
        from .discovery_search import funnel
        discovery=funnel(root,now)
    except Exception as error:discovery={'leads':0,'error':type(error).__name__}
    run_id = os.environ.get('GITHUB_RUN_ID', '')
    attempt = os.environ.get('GITHUB_RUN_ATTEMPT', '1')
    run = f'{run_id}.{attempt}' if run_id.isdigit() and attempt.isdigit() else None
    comparison_status = ai_usage.upload(store,now.date().isoformat(),kinds,corpus,review,runtime,
                                        model=selected_model(), run=run, measurements=measurements, snapshot=snapshot)
    if run and comparison_status != 'published':
        print('::warning::AI comparison ' + comparison_status)
    summary=os.environ.get('GITHUB_STEP_SUMMARY')
    if summary:
        try:
            with open(summary,'a',encoding='utf-8') as stream:
                stream.write(ai_usage.markdown(kinds,corpus,review,runtime,discovery))
                stream.write(f'\n[AI 모델 비교](https://github.com/{REPOSITORY}/blob/briefing-data/{model_comparison.REPORT}) · {comparison_status}\n')
        except OSError:pass
    return {'usage':kinds,'comparison_status':comparison_status,'gate_corpus':corpus,'ops_review':review,'runtime':runtime,'discovery':discovery}


def runtime_report(root,top=8):
    """Packed size of the runtime as saved today and its largest parts (2026-11-27: back at 98% with 2/1-day
    retention and no way to see what grew). Allowlist folder names and sizes only; never fails the day.
    2026-11-28: plus how many stored runs, inputs and documents the current records still reference."""
    from .age_state import pack_runtime,runtime_breakdown
    try:
        rows=runtime_breakdown(root)
        out={'packed':len(pack_runtime(root)),'files':sum(r['files'] for r in rows),'groups':rows[:top]}
    except Exception as error:
        return {'status':'failed','reason':type(error).__name__}
    try:out['references']=runtime_retention.referenced_share(root)
    except Exception as error:out['references']={'status':'failed','reason':type(error).__name__}
    # 2026-11-29: what today's prune removed, stale candidates and page-index entries included (counts only).
    last=load(safe_path(root,runtime_retention.LAST),None)
    # 'prompts' (2026-11-29): prompt.txt copies removed from stored runs; it was dropped here and the effect was invisible.
    if isinstance(last,dict):out['retention']={k:v for k,v in last.items() if k in ('runs','inputs','documents','prompts','status','forgotten')}
    return out

def verify_provider_key(key, model):
    """Check access to the configured model without reserving a generation request."""
    provider = provider_for(model)
    request = Request(provider.origin + '/v1/models/' + model,
                      headers={**provider.headers(key), 'Accept': 'application/json'})
    try:
        with network_open(request) as response:
            model_info = json.loads(response.read(65536))
        if (not isinstance(model_info, dict) or model_info.get(provider.model_object_field) != 'model'
                or model_info.get('id') != model):
            raise ValueError('unexpected model response')
    except HTTPError as error:
        code = error.code
        error.close()
        raise ValueError(f'{provider.name} authentication check failed: HTTP {code}') from None
    except (OSError, ValueError):
        raise ValueError(f'{provider.name} authentication check unavailable') from None


def cloud_run(root,now=None,check_only=True,store=None,resume=False,retry=False,probe_only=False,close_unresolved=False,investigate=True,refresh_completed=False,verify_auth=False,merge_only=False,republish=False):
    trusted_environment()
    if type(refresh_completed) is not bool:raise ValueError('refresh_completed must be boolean')
    if refresh_completed and (check_only or resume or retry or probe_only or close_unresolved):raise ValueError('manual refresh requires execute without recovery flags')
    if type(investigate) is not bool:raise ValueError('investigate must be boolean')
    root=Path(root).resolve();now=now or datetime.now(SEOUL)
    if now.tzinfo is None:raise ValueError('timezone required')
    now=now.astimezone(SEOUL)
    if not check_only and os.environ.get('GITHUB_REF')!='refs/heads/main':raise ValueError('paid cloud execution requires main')
    store=store or GitHubStateStore(root,os.environ.get('GH_TOKEN',''),AgeState(root,safe_path(root,'.tools/cloud-state/identity.txt')))
    if merge_only or republish:
        event = os.environ.get('GITHUB_EVENT_NAME')
        producer = None
        if republish and event == 'workflow_run':
            producer = [int(os.environ['RECOVERY_RUN']), int(os.environ['RECOVERY_ATTEMPT'])]
        if ((event != 'workflow_dispatch' and not producer) or os.environ.get('GITHUB_REF') != 'refs/heads/main'
                or not check_only or resume or retry or probe_only or close_unresolved or refresh_completed or verify_auth
                or (merge_only and republish)):
            raise ValueError('collection recovery requires an isolated main check')
        from .collection_merge import merge
        config = load(root/'sources.yaml', None)
        if republish:
            from . import collection_recovery, recovery_publish
            if os.environ.get('BENEFIT_RECOVERY_PUBLISH') != 'true':
                raise ValueError('recovery publication disabled')
            state, _ = collection_recovery.read_state(store._api)
            claim = state['claims'].get(state['record']['blob'], {})
            if producer and (claim.get('producer') != producer or claim.get('publication')):
                return {'status':'no_new_recovery'}
        public_sha = restore_public(root, store, now)
        result = merge(store, config, now, public_sha)
        if republish:
            return recovery_publish.deliver(root, store, now, public_sha, producer)
        return result
    preflight=CloudSession.read_control(root,store)
    # Trusted runner applies the approved limit revision once with its short-lived token.
    revised=preflight.apply_limit_revision()
    resumed=False
    if (resume or retry or probe_only or close_unresolved or refresh_completed) and os.environ.get('GITHUB_EVENT_NAME')!='workflow_dispatch':
        raise ValueError('halt review, day retry, reservation close and grammar probe require a manual dispatch')
    if close_unresolved and (check_only or retry or probe_only):
        raise ValueError('closing a reservation runs the day itself; turn off check_only, retry and probe')
    if verify_auth and (not check_only or probe_only or os.environ.get('GITHUB_EVENT_NAME') != 'workflow_dispatch'
                        or os.environ.get('GITHUB_REF') != 'refs/heads/main'):
        raise ValueError('provider authentication check requires a manual main check-only run')
    key = configured_key(root)
    budget = preflight.control['budget']
    requests = budget['requests']
    auth_halt = bool(budget['halted'] and requests and requests[-1].get('error_code') == 'http_401'
                     and requests[-1].get('model', budget['model']) == selected_model())
    recover_auth = auth_halt and (verify_auth or resume or not check_only)
    if verify_auth or recover_auth:
        verify_provider_key(key, selected_model())
    day=now.date().isoformat()
    closed_retry=preflight.close_unresolved(day,now) if close_unresolved else False
    if resume or recover_auth:
        resumed=preflight.resume_after_review(now)
    if not check_only or probe_only:
        if not preflight.control['active']:return {'status':'handoff_required'}
        control=preflight.control;budget=control['budget']
        # Monthly cap reached: stop for this run only. The workflow stays enabled so the next
        # Seoul calendar month resumes by itself; only the ledger decides.
        if TrialBudget.exhausted(budget,now):return {'status':'trial_budget_limit'}
    session=CloudSession.restore(root,store)
    budget=TrialBudget(safe_path(root,BUDGET)).summary()
    summary={'model':selected_model(),'requests':len(budget['requests']),'exposure_microdollars':budget['exposure_microdollars'],
             'day_status':session.control['days'].get(day,{}).get('status'),'active':session.control['active'],
             'halt_resumed':resumed}
    if verify_auth or recover_auth:
        summary['provider_auth'] = 'passed'
    if probe_only:
        # Paid but tiny; never marks a day. Persists the probe cache and the ledger row.
        full=runtime_room(root,now)
        if full:return dict(summary,**full)
        client=AIClient(safe_path(root,'.tools/claude-trial/live'),
                            TrialBudget(safe_path(root,BUDGET),checkpoint=session.checkpoint_budget),key)
        schema=research_wire_schema()
        if investigate:
            from .investigation_contract import schema as investigation_schema
            schema=investigation_schema(schema)
        probe=client.grammar_probe(schema)
        # Every other kind's schema too (2026-11-14: the topic schema became static and changed once),
        # and the measurement variants on the festival schema. Already-probed ones are cached and free.
        from . import wire_format
        from .claude_trial import VARIANTS
        others={}
        try:
            for kind in wire_format.WIRES:
                if kind!='research':others[kind]=client.grammar_probe(wire_format.schema_for(kind,None))
            # Stage 1 follow-up search (2026-11-20): proves the key may use the web search tool (Console setting).
            others['web_search']=client.web_search_probe()
            for variant in VARIANTS:
                if variant!='baseline':
                    others['festival:'+variant]=client.grammar_probe(wire_format.schema_for('festival',None),variant=variant)
        finally:
            session.save_runtime()
        passed=probe['status']=='passed' and all(row['status']=='passed' for row in others.values())
        return dict(summary,status='probe_passed' if passed else 'probe_rejected',probe=probe,
                    probes={name:{k:row.get(k) for k in ('status','cached','detail','usage')} for name,row in others.items()})
    if check_only:
        data=dict(session.control)
        data['check']={'snapshot_sha256':snapshot_digest(data),'ref':os.environ.get('GITHUB_REF',''),
                       'code_sha':os.environ.get('GITHUB_SHA',''),'run_id':os.environ.get('GITHUB_RUN_ID','')}
        session._commit(data)  # Confirms contents:write without day or provider admission.
        return dict(summary,status='check_passed',exhibitions=exhibition_review.pending_counts(root),
                    http_limits={'ai_snapshot':AI_SNAPSHOT_HTTP_LIMIT,'general':GENERAL_HTTP_LIMIT},
                    subscription_number=subscription_pick.number_diagnostics(root),
                    limit_revision_applied=revised,expires_at=data['expires_at'],
                    cap_kind=data['budget'].get('cap_kind'),
                    month_exposure_microdollars=TrialBudget.month_exposure(data['budget'],now))
    if not session.control['active']:return {'status':'handoff_required'}
    # No clock gate: today's completed free collection (todays_refresh) decides when the day runs.
    if not retry and not closed_retry and not refresh_completed and day in session.control['days']:
        return {'status':'already_completed_today' if session.control['days'][day]['status']=='completed' else 'previous_attempt_requires_review'}
    # Before the day (or its one retry) is used: a state too large to save afterwards never spends.
    full=runtime_room(root,now)
    if full:return full
    retried=False
    if retry:
        if todays_refresh(store,now)!='ready':return {'status':'waiting_for_existing_refresh'}
        retried=session.retry_rejected_day(day,now)
        # The remote row keeps the original outcome; the inner local mirror must not see today.
        save(safe_path(root,'cache/ai_daily/days.json'),{'days':{k:v for k,v in session.control['days'].items() if k!=day}})
    if closed_retry:
        retried=True
        save(safe_path(root,'cache/ai_daily/days.json'),{'days':{k:v for k,v in session.control['days'].items() if k!=day}})
    refresh=todays_refresh(store,now)
    if refresh=='missing' and now.hour>=FALLBACK_REFRESH_HOUR:
        dispatch_refresh(store);return {'status':'refresh_dispatched'}  # Its completion triggers this workflow.
    if refresh!='ready':return {'status':'waiting_for_existing_refresh','refresh':refresh}
    public_lease=restore_public(root,store,now)
    try:crawl=pipeline_timing.crawl_window(store._api,now)
    except Exception:crawl=None  # Timing is a display aid; it never blocks the day.
    if refresh_completed:
        retried=session.refresh_completed_day(day,now)
        save(safe_path(root,'cache/ai_daily/days.json'),{'days':{k:v for k,v in session.control['days'].items() if k!=day}})
    if not retried:session.mark_day(day)
    save(safe_path(root,'ai-automation.json'),{'enabled':True,'recurring_spend_approved':True,
         'public_application_approved':True,'remote_delivery_approved':False,'max_ai_candidates_per_day':MAX_DAILY_RESEARCH,
         'max_ai_verifications_per_day':MAX_DAILY_VERIFY,'investigate_missing_conditions':investigate})
    try:
        # Today's free collection, when uploaded, replaces a second listing collection.
        snapshot=collection_snapshot.restore(store,now)
        result=daily(root,now=now,online=True,allow_spend=True,publish=True,snapshot=snapshot)
        if result['status'] not in ('completed','credit_exhausted'):raise ValueError('inner daily did not complete')
        exhibition_review.append_summary(root, result.get('collection') or {}, now)
        session.save_runtime()
        if result['status']=='credit_exhausted':
            # Results already received stay; the day is failed, the trial is not halted, tomorrow runs normally.
            # The status goes up first so the admin page and this snapshot show it the same day.
            write_ai_status(root,'credit_exhausted',day,now);upload_ai_status(root,store)
            delivery=publish_snapshot(root,store,now,key,expected_sha=public_lease,crawl=crawl)
            session.finish(day,'failed')
            return {'status':'credit_exhausted','day':day,'delivery':delivery}
        after=TrialBudget(safe_path(root,BUDGET)).summary();new=after['requests'][summary['requests']:]
        # A refused measurement request is reported on its own: it is not part of the day's results.
        measurement=result.get('measurement') or {}
        measured=set(measurement.get('request_ids') or [])
        failures=[row.get('error_code','unknown') for row in new if row['status']!='completed' and row['id'] not in measured]
        measurement['provider_failures']=[row.get('error_code','unknown') for row in new if row['status']!='completed' and row['id'] in measured]
        status='completed_with_provider_failure' if failures or after['halted'] else 'completed'
        write_ai_status(root,'ok' if status=='completed' else 'failed',day,now);upload_ai_status(root,store)
        delivery=publish_snapshot(root,store,now,key,expected_sha=public_lease,crawl=crawl)
        session.finish(day,'completed')
        try:review=day_review(root,store,now,summary['requests'],delivery.get('pick_visibility'),delivery.get('snapshot_commit'))  # After publication: it never delays or blocks the day.
        except Exception:review={}
        # 2026-11-28: the review's paid answers, probe record and day record were written after the runtime save
        # and lost every day. Save once more; a failure here leaves the published day as it is.
        try:session.save_runtime();review['after_review_save']='ok'
        except Exception as error:review['after_review_save']='failed: '+type(error).__name__
        return {'status':status,'delivery':delivery,'new_requests':len(new),'provider_failures':failures,
                'halted':after['halted'],'retried_day':retried,'picks':pick_report(result),
                'tab_checks':result.get('tab_checks') if isinstance(result.get('tab_checks'),dict) else None,'measurement':{k:v for k,v in measurement.items() if k!='request_ids'},
                'exhibitions':exhibition_review.pending_counts(root),**review}
    except Exception:
        # Preserve results if possible; unresolved remote reservations still block restarts.
        try:session.save_runtime();session.finish(day,'failed')
        except Exception:pass
        try:write_ai_status(root,'failed',day,now);upload_ai_status(root,store)
        except Exception:pass
        raise


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true')
    args=parser.parse_args()
    try:result=cloud_run(Path(__file__).resolve().parents[1],check_only=not args.execute)
    except Exception:
        print('cloud_stopped_requires_review');return 1
    print(json.dumps(result,sort_keys=True));return exit_code(result)


def exit_code(result):
    """A finished day with provider rejections must not look green in Actions."""
    if result.get('status') in ATTENTION:
        if result['status']=='credit_exhausted':print('::error::Anthropic credit balance exhausted; today skipped, trial not halted, next day runs normally')
        elif result['status']=='runtime_too_large':print('::error::encrypted AI runtime is near its size limit ('+str(result.get('reason'))+'); no paid call was made')
        elif result['status']=='probe_rejected':print('::error::grammar probe rejected a schema or request variant; trial not halted')
        else:print('::error::AI provider rejected '+str(len(result.get('provider_failures',[])))+' request(s); trial halted='+str(result.get('halted')))
        return 1
    return 0


if __name__=='__main__':raise SystemExit(main())
