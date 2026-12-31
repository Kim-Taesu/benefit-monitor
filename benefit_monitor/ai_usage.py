"""Public per-kind AI usage for each AI day (approved 2026-11-24: counts and cost, no text).

The daily AI run adds one row to briefing-data `ai-usage.json`: for each request kind, how many paid
requests it made, how many failed, the ledger charge in USD and web searches, plus the gate corpus
replay counts. The quality report sets these next to what the public page shows from each kind, so a
kind that costs every day and changes nothing visible is easy to see.

Kinds come from each run's metadata; measurement requests (a variant other than baseline) are counted as `<kind>:measure`;
requests without a run folder (web search follow-ups, grammar probes) as `other`.
"""
import base64
from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo
import json
import re
from pathlib import Path

from . import model_comparison as comparison, tuning

FILE = 'ai-usage.json'
KEEP_DAYS = tuning.value('usage.keep_days')  # config/tuning.json


def _kind(runs, request_id):
    try:
        meta = json.loads((Path(runs) / request_id / 'metadata.json').read_text())
    except (OSError, ValueError):
        return 'other'
    kind = meta.get('kind') if isinstance(meta.get('kind'), str) else 'other'
    # Every request records its variant; 'baseline' is the regular request (2026-11-25: all were counted as measure),
    # and so is a kind's approved regular setting (benefit adaptive-high, 2026-11-26: it was counted as measure).
    from .pick_common import REGULAR_VARIANTS
    variant = meta.get('variant')
    return kind if variant in (None, 'baseline', REGULAR_VARIANTS.get(kind)) else kind + ':measure'


def _searches(row):
    try:
        return int(((row.get('usage') or {}).get('server_tool_use') or {}).get('web_search_requests') or 0)
    except (TypeError, ValueError):
        return 0


def summarize(rows, runs):
    """{kind: {requests, failed, usd, web_searches}} for ledger rows made today."""
    kinds = defaultdict(lambda: dict(requests=0, failed=0, usd=0.0, web_searches=0))
    for row in rows:
        entry = kinds[_kind(runs, row['id'])]
        entry['requests'] += 1
        entry['failed'] += row['status'] not in ('completed',)
        entry['usd'] += (row.get('charged_microdollars') or 0) / 1_000_000
        entry['web_searches'] += _searches(row)
    return {k: dict(v, usd=round(v['usd'], 6)) for k, v in sorted(kinds.items())}


def pick_visibility(briefing, day):
    """당일 공개본에서 확인한 추천 표시 여부만 기록한다. 과거 자료는 미확인으로 둔다."""
    try:
        generated = datetime.fromisoformat(briefing['generated_at'])
        if generated.tzinfo is None or generated.astimezone(ZoneInfo('Asia/Seoul')).date().isoformat() != day:
            return {}
        result = {}
        for kind in ('benefit', 'subscription', 'festival', 'grocery'):
            pick = briefing.get(kind + '_pick') or {}
            result[kind] = bool(pick.get('source') == 'ai' and pick.get('picks')
                                and pick.get('day', day) == day)
        return result
    except (KeyError, TypeError, ValueError, AttributeError):
        return {}


def add_day(history, day, kinds, corpus=None, review=None, runtime=None):
    days = [d for d in (history or {}).get('days', []) if isinstance(d, dict) and d.get('day') != day]
    row = dict(day=day, kinds=kinds, total_usd=round(sum(k['usd'] for k in kinds.values()), 6),
               total_requests=sum(k['requests'] for k in kinds.values()))
    if corpus is not None:
        row['gate_corpus'] = corpus
    if review is not None:
        row['ops_review'] = review  # phase F: status, error codes, or findings of refs, enum codes and public quotes
    if runtime is not None:
        row['runtime'] = runtime  # 2026-11-27: packed runtime size and its largest allowlist folders
    days.append(row)
    days.sort(key=lambda d: d['day'])
    return dict(schema_version=1, days=days[-KEEP_DAYS:])


def combine(previous, current):
    """Accumulate paid activity, retaining the last known visibility for each kind."""
    merged = {k:dict(v) for k,v in previous.items()}
    for kind, values in current.items():
        entry = merged.setdefault(kind, {})
        for metric in ('requests', 'failed', 'web_searches', 'usd'):
            entry[metric] = entry.get(metric, 0) + values[metric]
        entry['usd'] = round(entry['usd'], 6)
        if 'shown' in values:
            entry['shown'] = values['shown']
    return merged


def update(data, day, kinds, corpus, review, runtime, model, run, measurements):
    previous = comparison.history(data)
    if any(r.get('run') == run for r in previous):
        return data
    if previous and day < previous[-1]['day']:
        raise ValueError('out-of-order AI usage')
    row = comparison.sample(day, model, kinds, review, measurements)
    old = next((d['kinds'] for d in data['days'] if d['day'] == day), {})
    result = add_day(data, day, combine(old, kinds), corpus, review, runtime)
    result['model_runs'] = comparison.append(previous, row, run)
    return result


def _write(store, filename, sha, content):
    body = {'message': 'Update ' + filename, 'branch': 'briefing-data',
            'content': base64.b64encode(content.encode()).decode()}
    if sha:
        body['sha'] = sha
    store._api('contents/' + filename, body)


def reconcile_deployments(store, rows):
    """The snapshot is dispatched asynchronously. Count only a matching release job."""
    pending = {r['snapshot']:r for r in rows if r.get('snapshot') and 'deployed' not in r}
    if not pending:
        return
    path = 'actions/workflows/briefing-pages.yml/runs?branch=main&event=workflow_dispatch&per_page=30'
    for run in store._api(path)['workflow_runs']:
        snapshot = run.get('display_title', '').removeprefix('승인 스냅샷 게시 ')
        if snapshot not in pending or run['status'] != 'completed' or type(run['id']) is not int:
            continue
        jobs = store._api(f"actions/runs/{run['id']}/jobs")['jobs']
        results = [step['conclusion'] for job in jobs if job['name'] == 'deploy-cloudflare'
                   for step in job.get('steps',[]) if step['name'] == 'Verify the release served by ktslab.xyz']
        if results in (['success'], ['failure']):
            pending[snapshot]['deployed'] = results == ['success']
        elif run['conclusion'] == 'failure':
            pending[snapshot]['deployed'] = False
        del pending[snapshot]


def publish_report(store, rows):
    text = comparison.dashboard(rows)
    try:
        meta = store._api('contents/' + comparison.REPORT + '?ref=briefing-data')
    except ValueError as error:
        if str(error) != 'GitHub state request failed: http_404':
            raise
        meta = {}
    if meta and base64.b64decode(meta['content']).decode() == text:
        return
    _write(store, comparison.REPORT, meta.get('sha'), text)


def upload(store, day, kinds, corpus, review, runtime, *, model, run, measurements, snapshot=None):
    """Never recreate missing history. A repeated run can repair a failed report write."""
    try:
        meta = store._api('contents/' + FILE + '?ref=briefing-data')
        data = json.loads(base64.b64decode(meta['content']))
        if not data['days'] or not meta['sha'] or not run or not kinds:
            return 'missing_data'
        result = update(data, day, kinds, corpus, review, runtime, model, run, measurements)
        if result is not data:
            if snapshot and re.fullmatch('[0-9a-f]{40}', snapshot):
                result['model_runs'][-1]['snapshot'] = snapshot
            try:
                reconcile_deployments(store, result['model_runs'])
            except (ValueError, KeyError, TypeError, OSError):
                print('::warning::AI deployment evidence unavailable')
            _write(store, FILE, meta['sha'], json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    except Exception:
        return 'usage_failed'
    try:
        publish_report(store, result['model_runs'])
        return 'published'
    except Exception:
        return 'report_failed'


def markdown(kinds, corpus=None, review=None, runtime=None, discovery=None):
    lines = ['## AI 사용량', '', '| 종류 | 요청 | 실패 | 비용(USD) | 웹 검색 |', '|---|---|---|---|---|']
    lines += [f'| {k} | {v["requests"]} | {v["failed"]} | {v["usd"]:.4f} | {v["web_searches"]} |' for k, v in kinds.items()]
    if corpus:
        lines += ['', '## 자동 공개 게이트 재생', '']
        if corpus.get('status') != 'ok':
            lines.append(f'- 상태: {corpus.get("status")}')
        else:
            lines.append(f'- 사례 {corpus["records"]}건({corpus["oldest"]}~{corpus["newest"]}), 오늘 추가 {corpus["added"]}, '
                         f'정리 {corpus["dropped"]}')
            lines.append(f'- 지금 코드로 다시 판정: 그대로 {corpus["unchanged"]} · 공개→보류 {corpus["publish_to_held"]} · '
                         f'보류→공개 {corpus["held_to_publish"]} · 사유만 바뀜 {corpus["reasons_changed"]} · 재생 실패 {corpus["replay_failed"]}')
            if corpus.get('reasons_added') or corpus.get('reasons_removed'):
                lines.append(f'- 새로 붙은 사유 {corpus.get("reasons_added")} · 빠진 사유 {corpus.get("reasons_removed")}')
    if review:
        lines += ['', '## AI 공개 화면 점검', '', f'- 상태: {review.get("status")}']
        lines += [f'- `{f["ref"]}` {f["field"]} — {f["issue"]}: “{f["quote"]}”' for f in review.get('findings') or []]
        if review.get('invalid'):
            lines.append(f'- 인용 검증에서 제외한 지적 {review["invalid"]}건')
        if review.get('errors'):
            lines.append(f'- 거절 사유: {", ".join(review["errors"])}')
        if review.get('screened'):
            lines.append(f'- 코드가 오탐으로 버린 지적: {review["screened"]}')
        if review.get('reason'):
            lines.append(f'- 멈춘 이유: {review["reason"]}')
    if runtime:
        lines += ['', '## 실행 상태 파일 구성', '']
        if runtime.get('groups') is None:
            lines.append(f'- 상태: {runtime.get("status")} {runtime.get("reason") or ""}'.rstrip())
        else:
            lines.append(f'- 압축 {runtime["packed"] / 1024 / 1024:.2f} MiB · 파일 {runtime["files"]}개 (상한 16 MiB, 암호화 전)')
            lines += ['', '| 폴더 | 파일 | 원본(KiB) | 압축 추정(KiB) |', '|---|---|---|---|']
            lines += [f'| {g["group"]} | {g["files"]} | {g["bytes"] // 1024} | {g["packed"] // 1024} |' for g in runtime['groups']]
            refs = runtime.get('references') or {}
            if refs.get('status') == 'ok':  # 2026-11-28: what the current records still hold (never pruned)
                lines += ['', '| 정리 대상 폴더 | 저장 | 현재 기록이 참조(정리 안 됨) |', '|---|---|---|']
                lines += [f'| {k} | {refs[k]["stored"]} | {refs[k]["referenced"]} |' for k in ('runs', 'inputs', 'documents') if k in refs]
            kept = runtime.get('retention') or {}
            if kept.get('status') == 'pruned':  # 2026-11-29
                gone = kept.get('forgotten') or {}
                lines.append(f'- 오늘 정리: 실행 기록 {kept.get("runs", 0)} · 입력 {kept.get("inputs", 0)} · 원문 사본 {kept.get("documents", 0)}'
                             f' · 프롬프트 사본 {kept.get("prompts", 0)}'
                             f' (오래된 후보 {gone.get("candidates", 0)}건 · 원문 목록 {gone.get("pages", 0)}건 연결 해제)')
    if discovery:  # 2026-11-30: where discovery leads stop (host names and status codes only)
        lines += ['', '## 발굴 검색 흐름', '']
        run = discovery.get('last_run') or {}
        if run:
            lines.append(f'- 오늘 실행: {run.get("status")} · 요청 {run.get("requests", 0)} · 검색 {run.get("searches", 0)} · '
                         f'새 후보 {run.get("new_leads", 0)} · 미등록 사이트 {run.get("source_candidates", 0)}')
        lines.append(f'- 유효 후보(14일) {discovery.get("leads", 0)}건')
        if discovery.get('lead_rows'):
            lines += ['', '| 찾은 날 | 지역 | 출처 | 호스트 | 조사 상태 | 게이트 사유 |', '|---|---|---|---|---|---|']
            lines += [f'| {r["found"]} | {r["area"]} | {r["source"]} | {r["host"]} | {r["status"]} | {", ".join(r["reasons"]) or "-"} |'
                      for r in discovery['lead_rows']]
        for label, key in (('오늘 미등록 사이트', 'candidate_hosts_today'), ('30일 미등록 사이트', 'candidate_hosts_30d')):
            hosts = discovery.get(key) or []
            lines.append(f'- {label}: ' + (', '.join(f'{h} {n}' for h, n in hosts) if hosts else '없음'))
    return '\n'.join(lines) + '\n'
