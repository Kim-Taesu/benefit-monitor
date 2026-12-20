"""전시별 결과는 Actions 요약에만, 기관별 집계는 실행 로그에도 남긴다."""
from collections import Counter
from datetime import date
import os
import re
from ssl import SSLError
from urllib.error import HTTPError, URLError

from .cost_policy import AI_SNAPSHOT_HTTP_LIMIT
from .models import Benefit
from .official_reader import project_path
from .store import load

SOURCES = {'mmca': '국립현대미술관', 'museum': '국립중앙박물관'}
MISSING = {'event_period': '기간', 'eligibility': '대상', 'fee_status': '유료 여부',
           'cost_details': '비용 조건', 'application_method': '신청 방법'}
CODES = set("""
ongoing upcoming ended not_benefit ai_contradicted official_fetch_failed investigation_reread_failed
validated_draft rejected_draft stopped_before_result awaiting_api_authorization unreadable_result
credit_exhausted research_limit verify_limit http_limit no_results contract disputed core_missing not_personal closed_by_source
cost_missing no_current_evidence single_source year_trap past_signal taken_down stale_check
no_relevant_links unsupported_document access_blocked unresolved_conflict budget_exhausted
insufficient_evidence no_new_evidence invalid_document invalid_model_output model_failed
""".split())


FETCH_REASONS = {
    'robots denies URL': 'robots_denied', 'source failure cooldown': 'cooldown',
    'crawl-delay requires deferred fetch': 'crawl_delay', 'response exceeds 2 MiB': 'body_too_large',
    'insufficient official body': 'short_body', 'unsupported body content type': 'content_type',
    'unapproved official URL': 'unapproved_url',
    'Public HTTP request budget exhausted; stop until next run': 'request_budget',
}
ERROR_TYPES = {'TimeoutError': 'timeout', 'SSLError': 'tls', 'SSLCertVerificationError': 'tls',
               'UnicodeDecodeError': 'encoding', 'HTTPError': 'http_error', 'URLError': 'network',
               'ConnectionResetError': 'network', 'ValueError': 'value_error', 'RuntimeError': 'runtime_error'}
FETCH_CODES = set(FETCH_REASONS.values()) | set(ERROR_TYPES.values()) | {
    'http_403', 'http_404', 'http_429', 'http_5xx', 'other'}


def fetch_detail(error):
    """예외 본문과 URL을 남기지 않고 원문 요청 실패를 구분한다."""
    if isinstance(error, HTTPError):
        if error.code in (403, 404, 429):
            return f'http_{error.code}'
        return 'http_5xx' if isinstance(error.code, int) and 500 <= error.code < 600 else 'http_error'
    cause = error.reason if isinstance(error, URLError) else error
    if isinstance(cause, TimeoutError):
        return 'timeout'
    if isinstance(cause, SSLError):
        return 'tls'
    if isinstance(error, (ValueError, RuntimeError)) and len(error.args) == 1 and isinstance(error.args[0], str):
        return FETCH_REASONS.get(error.args[0], ERROR_TYPES.get(type(error).__name__, 'other'))
    return ERROR_TYPES.get(type(error).__name__, 'other')


def failure_label(row):
    label = code(row['code'])
    if label in ('official_fetch_failed', 'investigation_reread_failed'):
        detail = row.get('fetch_detail')
        if not isinstance(detail, str) or detail not in FETCH_CODES:
            detail = ERROR_TYPES.get(row.get('error_type'))
        if detail:
            return f'{label} · {detail}'
    return label


def code(value):
    # 모델 응답, 오류 본문, URL 등 자유 문자열을 실행 요약으로 전달하지 않는다.
    return value if isinstance(value, str) and value in CODES else '미확인'


def research_status(cid, review, rows, failures, state):
    if cid in failures:
        return failure_label(failures[cid])
    if cid not in rows:
        if 'exhibition_order' not in review:
            return '조사 순번 기록 없음'
        if cid not in review['exhibition_order']:
            return '조사 대상 아님'
        if review.get('credit_exhausted'):
            return 'credit_exhausted'
        return code(review.get('stopped'))
    row = state.get(cid, {})
    reused = rows[cid] == 'unchanged'
    status = row.get('model_status') if reused else rows[cid]
    parts = [code(status)]
    if reused:
        parts.insert(0, '기존 결과 재사용')
    investigation = row.get('investigation_status')
    if investigation and investigation not in ('sufficient_evidence', status):
        parts.append(code(investigation))
    if investigation and investigation != 'sufficient_evidence':
        labels = [label for key, label in MISSING.items() if key in row.get('missing_fields', [])]
        if labels:
            parts.append('미확인(' + ', '.join(labels) + ')')
    decision = row.get('auto_publish') or {}
    if decision.get('publish'):
        parts.append('공개 기준 통과')
    for reason in decision.get('reasons', []):
        if reason != 'investigation_' + str(investigation):
            parts.append(code(reason))
    return ' · '.join(parts)


def _outcomes(root, report, stamp):
    def read(path):
        return load(project_path(root, path), {})

    review = report.get('ai_review', {})
    state = read('cache/ai_review/state.json').get('items', {})
    verified = read('cache/ai_verify/state.json').get('items', {})
    verification_run = report.get('ai_verify', {})
    verify_failures = {r['item_id']: r for r in verification_run.get('failures', [])}
    verify_wait = verification_run.get('exhibition_wait', {})
    rows = {r['candidate_id']: r['status'] for r in review.get('rows', [])}
    failures = {r['candidate_id']: r for r in review.get('failures', [])
                if r['code'] in ('official_fetch_failed', 'investigation_reread_failed')}

    def outcome(cid):
        check = verified.get(cid, {})
        verification = '이번 실행 기록 없음'
        if cid in verify_failures:
            verification = failure_label(verify_failures[cid])
        elif cid in verify_wait:
            verification = code(verify_wait[cid])
        elif check.get('last_checked_at') == stamp:
            decision = check.get('decision') or {}
            verification = code(decision['reason']) if decision.get('reason') else '판정 없음'
        status = research_status(cid, review, rows, failures, state)
        return verification, status

    return outcome


def summary(root, report, now):
    def read(path):
        return load(project_path(root, path), {})

    data = read('delivery/public/briefing.json')
    records = data.get('operational_state', {}).get('items', {})
    queue = {r['id'] for r in report.get('review_queue', [])}
    published = {Benefit(i['source'], i['url'], '', '').id for i in data.get('items', [])}
    review = report.get('ai_review', {})
    order = {cid: rank for cid, rank in review.get('exhibition_order', {}).items() if type(rank) is int}
    stamp = now.isoformat()
    candidates = [cid for cid, record in records.items()
                  if record.get('source') in SOURCES and re.fullmatch('[a-f0-9]{24}', cid)
                  and (cid in queue or cid in order or record.get('last_seen_at') == stamp)]
    if not candidates:
        return ''
    outcome = _outcomes(root, report, stamp)
    collected = report.get('collection', {}).get('successful_sources', [])
    lines = ['## 전시 후보 처리 결과', '', '조사 순번은 전체 조사 후보 기준입니다. 공개본은 배포 전 생성한 자료입니다.', '',
             '| 기관 | 후보 ID | 검증 | 조사 순번 | 조사 결과와 보류 사유 | 공개본 |', '|---|---|---|---:|---|---|']
    for cid in sorted(candidates, key=lambda k: (order.get(k, float('inf')), k)):
        record = records[cid]
        source = record['source']
        verification, status = outcome(cid)
        if cid not in order:
            if record.get('ai_dismissed'):
                status = '제외 · ' + code(record['ai_dismissed'].get('reason'))
            elif record.get('last_seen_at') != stamp:
                status = '이번 목록에 없음' if source in collected else '목록 수집 미확인'
        included = '포함' if cid in published else '미포함'
        rank = order.get(cid, '-')
        lines.append(f'| {SOURCES[source]} | `{cid}` | {verification} | {rank} | {status} | {included} |')
    return '\n'.join(lines) + '\n\n'


def append_summary(root, report, now):
    path = os.environ.get('GITHUB_STEP_SUMMARY')
    if not path:
        return
    try:
        text = summary(root, report, now)
        if text:
            with open(path, 'a', encoding='utf-8') as stream:
                stream.write(text)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        # 보고 실패로 이미 수행한 조사 결과의 저장이나 공개를 막지 않는다.
        print('전시 후보 실행 요약 작성 실패')


def pending_counts(root):
    """저장된 마지막 실행의 대기 전시만 집계한다. 로그에는 고정 분류와 건수만 남긴다."""
    try:
        latest = load(project_path(root, 'cache/ai_daily/latest.json'), None)
        if not latest:
            return {'status': 'unavailable'}
        day = date.fromisoformat(latest['day']).isoformat()
        report = latest['collection']
        if not report.get('ai_review') or not report.get('ai_verify'):
            return {'status': 'unavailable'}
        outcome = _outcomes(root, report, report['verified_at'])
        counts = {}
        for source in SOURCES:
            ids = {r['id'] for r in report['review_queue'] if r['source'] == source}
            verification, research = Counter(), Counter()
            for cid in ids:
                check, result = outcome(cid)
                verification[check] += 1
                research[result] += 1
            counts[source] = dict(pending=len(ids), verify=dict(verification), research=dict(research))
        result = dict(status='ok', day=day, sources=counts)
        usage = report.get('cost_policy', {})
        stages = ('before_verify', 'verify', 'discovery', 'research', 'after_research')
        result['http'] = {k: usage[k] for k in ('request_limit', 'public_http_requests', *stages)
                          if type(usage.get(k)) is int and 0 <= usage[k] <= AI_SNAPSHOT_HTTP_LIMIT}
        return result
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {'status': 'unavailable'}
