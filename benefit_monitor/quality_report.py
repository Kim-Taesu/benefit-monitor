"""Product-level quality report for a published briefing.json (2026-11-24).

Until now people found what went wrong by looking at the page: a 청약 summary that named a step that had
ended, a Monday grocery survey silently replaced by Friday's, empty topic cards, a festival pick with no
Seoul-area candidate. Each of those passed every unit test and every publish gate, because the gates fall
back to something safe and say nothing. This report re-reads what visitors get and fails loudly when a
section is stale, empty, fell back, or no longer passes today's checks.

    python3 -m benefit_monitor.quality_report --briefing briefing.json [--previous older.json] [--now ISO]
    python3 -m benefit_monitor.quality_report --git-ref FETCH_HEAD   # briefing-data history

Exit 0 = no errors (warnings are listed), 1 = at least one error or the briefing could not be read.
Offline by default. --check-missing-festivals permits bounded official detail checks. No model calls.
"""
import argparse
import json
import os
import re
import subprocess
import sys
from collections import Counter, namedtuple
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from importlib import import_module
from pathlib import Path
from zoneinfo import ZoneInfo

from . import live_check, operations, retail, tuning
from .tab_picks import TAB_PICKS

KST = ZoneInfo('Asia/Seoul')
Finding = namedtuple('Finding', 'level section message')
# config/tuning.json; festivals, health notices and subscriptions are fetched daily.
SECTION_MAX_AGE_HOURS = tuning.value('quality.section_max_age_hours')
MEAT_MAX_AGE_DAYS = tuning.value('quality.meat_max_age_days')
DAY_UNTIL = re.compile(r'(?:(?P<m>\d{1,2})\s*월\s*)?(?P<d>\d{1,2})\s*일\s*까지')


def _kst_day(value):
    return datetime.fromisoformat(value).astimezone(KST).date()


def _previous_weekday(day):
    day -= timedelta(days=1)
    # Fixed Korean public holidays. Movable and substitute holidays still need review.
    fixed = {(1, 1), (3, 1), (5, 5), (6, 6), (8, 15), (10, 3), (10, 9), (12, 25)}
    while day.weekday() >= 5 or (day.month, day.day) in fixed:
        day -= timedelta(days=1)
    return day


def _sections(data, now):
    found = []
    generated = datetime.fromisoformat(data['generated_at'])
    groceries = data.get('groceries') or {}
    produce = (groceries.get('produce') or {}).get('survey_date')
    if produce:
        # KAMIS surveys retail prices on weekdays; the newest one before the run's day must be there.
        # A public holiday makes this a false alarm, which the message says.
        expected = _previous_weekday(generated.astimezone(KST).date())
        if date.fromisoformat(produce) < expected:
            found.append(Finding('error', '장보기', f'농산물 조사일 {produce} — {expected} 조사가 있어야 합니다'
                                                   ' (그날이 공휴일이면 무시)'))
    meat = (groceries.get('meat') or {}).get('survey_date')
    if meat and (generated.astimezone(KST).date() - date.fromisoformat(meat)).days > MEAT_MAX_AGE_DAYS:
        found.append(Finding('warn', '장보기', f'축산물 조사일 {meat}이 {MEAT_MAX_AGE_DAYS}일보다 오래됐습니다'))
    for key, name in (('festivals', '축제'), ('health_notices', '보건소'), ('subscriptions', '청약')):
        section = data.get(key)
        if not isinstance(section, dict):
            found.append(Finding('error', name, f'{key} 섹션이 공개본에 없습니다'))
            continue
        try:
            age = (generated - datetime.fromisoformat(section['fetched_at'])).total_seconds() / 3600
        except (KeyError, TypeError, ValueError):
            found.append(Finding('error', name, f'{key}.fetched_at 을 읽을 수 없습니다'))
            continue
        if age > SECTION_MAX_AGE_HOURS:
            found.append(Finding('error', name, f'{key} 수집이 공개 시각보다 {age:.0f}시간 오래됐습니다'))
    if not ((data.get('health_notices') or {}).get('boards')):
        found.append(Finding('error', '보건소', '보건소 공지 게시판이 0곳입니다'))
    if not ((data.get('subscriptions') or {}).get('items')):
        found.append(Finding('warn', '청약', '청약 단지가 0곳입니다'))
    return found


def _missing_festivals(data, previous, *, same_day=(), cancellation_facts=None):
    from . import festival_status
    current = (data.get('festivals') or {}).get('items')
    if not isinstance(current, list):
        return []
    ids = {row['id'] for row in current}
    day = _kst_day(data['generated_at'])
    prior = ((previous or {}).get('festivals') or {}).get('items') or []
    # 최근 공개본부터 비교해 같은 ID의 수정 전 일정이 다시 경고에 잡히지 않게 한다.
    missing = []
    for row in (*same_day, *prior):
        if row['id'] in ids:
            continue
        ids.add(row['id'])
        if date.fromisoformat(row['end']) >= day:
            missing.append(row)
    confirmed = set()
    if cancellation_facts is not None:
        confirmed = festival_status.confirm(missing)
        for row in missing:
            if row['id'] in confirmed:
                cancellation_facts.append(f"한국관광공사 상세에서 취소 확인 · [{row['name']}]({row['url']})")
    unknown = [r['name'] for r in missing if r['id'] not in confirmed]
    if not unknown:
        return []
    return [Finding('warn', '축제', f'종료일이 지나기 전 목록에서 사라진 축제 {len(unknown)}건 · 원인 미확인 · 공식 목록 재확인 필요 · '
                    + ', '.join(unknown[:5]))]


def _duplicate_events(items):
    """기간이 같고 행사명과 장소 근거가 겹치는 별도 URL만 수동 검토 대상으로 표시한다."""
    from .benefit_pick import QUOTED, WORD
    groups = {}
    for row in items:
        period = row.get('valid_from'), row.get('valid_until')
        if not all(period) or not row.get('url'):
            continue
        title, summary = row.get('title') or '', row.get('summary') or ''
        names = {q.strip() for q in QUOTED.findall(title) if len(q.strip()) >= 4}
        words = {w for w in WORD.findall(summary) if len(w) >= 4 and not any(ch.isdigit() for ch in w)}
        group = groups.setdefault(period, [])
        for other, other_names, other_words in group:
            if row['url'] == other['url']:
                continue
            shared = {q for q in names if q in (other.get('summary') or '')} | {q for q in other_names if q in summary}
            same_title = len(title) >= 8 and title == other.get('title')
            if same_title or (shared and any(all(w not in q for q in shared) for w in words & other_words)):
                yield Finding('warn', '혜택', f"동일 행사 중복 의심 · {(other.get('title') or '')[:60]} / {title[:60]}")
        group.append((row, names, words))


def _items(data, now):
    found = []
    today = now.astimezone(KST).date()
    for item in data.get('items') or []:
        title = str(item.get('title', ''))[:40]
        until = item.get('valid_until')
        deadline = item.get('deadline_at')
        try:
            if until and date.fromisoformat(until) < today or deadline and datetime.fromisoformat(deadline) <= now:
                found.append(Finding('warn', '혜택', f'지난 항목이 공개 데이터에 남아 있습니다: {title}'))
                continue
        except ValueError:
            found.append(Finding('error', '혜택', f'날짜를 읽을 수 없습니다: {title}'))
            continue
        reason = retail.hold_reason(item)
        if reason:
            found.append(Finding('warn', '혜택', f'{retail.REASONS[reason]}: {title}'))
        # 2026-11-24 트레이더스: the summary said "29일까지" while valid_until was the 26th.
        if until:
            end = date.fromisoformat(until)
            for m in DAY_UNTIL.finditer(str(item.get('summary', ''))):
                month = int(m['m']) if m['m'] else end.month
                if month == end.month and int(m['d']) != end.day:
                    found.append(Finding('warn', '혜택', f'요약은 {month}월 {m["d"]}일까지인데 표시 기한은 {until}입니다: {title}'))
                    break
    found.extend(_duplicate_events(data.get('items') or []))
    return found


def _picks(data, now):
    """Every AI pick is checked again as of now, with the same public() the publish paths use."""
    found = []
    today = now.astimezone(KST).date().isoformat()
    kinds = [(k.key, k.module, data.get(k.basis), k.name) for k in TAB_PICKS]
    kinds.append(('grocery_pick', 'grocery_pick', data.get('groceries'), 'grocery'))
    for key, module, basis, name in kinds:
        pick = data.get(key)
        if not isinstance(pick, dict):
            continue  # live_check already warns about a missing pick
        if pick.get('source') == 'rule':
            found.append(Finding('warn', name, f'{key}: AI 문장 없이 기본 카드로 대체됐습니다'))
            continue
        if key != 'grocery_pick' and pick.get('day') != today:
            found.append(Finding('warn', name, f'{key}: {pick.get("day")} 추천이 오늘({today}) 보이고 있습니다'))
        try:
            again = import_module('.' + module, __package__).public(deepcopy(pick), basis, [], now) if basis else None
        except Exception as error:  # report, never crash on one section
            again, reason = None, type(error).__name__
        else:
            reason = None
        if again is None or again.get('source') != 'ai':
            found.append(Finding('error', name, f'{key}: 공개된 AI 문장이 지금 기준 검사를 통과하지 못합니다'
                                                + (f' ({reason})' if reason else '')))
        elif pick.get('summary') and again.get('summary') is None:
            found.append(Finding('error', name, f'{key}: 요약문이 지금 기준 검사에서 빠집니다(끝난 항목을 말함)'))
    return found


def _topics_and_festivals(data, now):
    found = []
    cards = data.get('topic_cards') or {}
    if not cards.get('topics'):
        found.append(Finding('error', '주제', '주제 카드가 0개입니다' + (' (규칙 대체 결과도 비어 있음)' if cards.get('used_fallback') else '')))
    from .festival_pick import host
    festivals = data.get('festivals')
    current = host(festivals, now) if festivals else None
    if festivals and current is None:
        found.append(Finding('warn', '축제', '추천할 축제 후보가 2개 미만입니다'))
    elif current and not any(c['metro'] for c in current['candidates']):
        found.append(Finding('warn', '축제', '축제 추천 후보에 서울·경기·인천 축제가 없습니다'))
    return found


# What each AI kind visibly changes on the public page (2026-11-24, "AI를 의미 있게 쓰는가").
def _contribution(data):
    items = data.get('items') or []
    checks = data.get('tab_checks') or {}
    def pick(key):
        return 1 if (data.get(key) or {}).get('source') == 'ai' else 0
    return {
        'research': sum(1 for i in items if (i.get('review') or {}).get('kind') == 'ai_auto'),
        'verify': sum(1 for i in items if (i.get('review') or {}).get('kind') == 'ai_auto'),
        'topic': len((data.get('topic_cards') or {}).get('topics') or []) if not (data.get('topic_cards') or {}).get('used_fallback') else 0,
        'grocery': pick('grocery_pick'), 'festival': pick('festival_pick'), 'benefit': pick('benefit_pick'),
        'subscription': pick('subscription_pick'),
        'health': len(data.get('health_notes') or []),
        'notice_triage': len(checks.get('notices') or []),
        'festival_check': len(checks.get('festivals') or []),
    }


WHAT = {'research': '자동 공개 혜택', 'verify': '자동 공개 혜택(재확인)', 'topic': 'AI 주제 카드', 'grocery': 'AI 장보기 문장',
        'festival': 'AI 축제 문장', 'benefit': 'AI 혜택 문장', 'subscription': 'AI 청약 문장', 'health': '보건소 문장',
        'notice_triage': '접힌 행정 공지', 'festival_check': '축제 메모'}
IDLE_DAYS = tuning.value('quality.idle_days')


def _pick_history(days, kind, end):
    """이전 형식의 원장, 누락일, 미호출일을 미노출로 세지 않는다."""
    by_day = {d['day']: d.get('kinds', {}).get(kind, {}) for d in days}
    window = [by_day.get((end - timedelta(days=i)).isoformat(), {}) for i in range(IDLE_DAYS)]
    results = [r.get('shown') if r.get('requests') and (r.get('usd') or 0) > 0 else None for r in window]
    streak = 0
    for shown in results:
        if shown is not False:
            break
        streak += 1
    return results.count(True), sum(type(v) is bool for v in results), streak


def _ai_value(data, usage, *, check_visibility=True):
    """Facts: cost and visible result per kind. Warnings: a kind that paid for IDLE_DAYS with nothing visible
    today, and gate decisions that the current code would change."""
    found, facts = [], []
    days = (usage or {}).get('days') or []
    if not days:
        return found, ['AI 사용량 기록 없음(ai-usage.json)']
    last = days[-1]
    week = days[-IDLE_DAYS:]
    visible = _contribution(data)
    week_usd = sum(d.get('total_usd') or 0 for d in week)
    facts.append(f'AI {last["day"]}: 요청 {last.get("total_requests")}건 · ${last.get("total_usd", 0):.4f} '
                 f'(최근 {len(week)}일 ${week_usd:.4f})')
    for kind in sorted({k for d in week for k in d.get('kinds', {})}):
        today = last.get('kinds', {}).get(kind, {})
        paid = [d for d in week if d.get('kinds', {}).get(kind, {}).get('requests')]
        cost = sum(d['kinds'][kind].get('usd') or 0 for d in paid)
        base = kind.split(':')[0]
        shown = visible.get(base)
        facts.append(f'AI {kind}: 오늘 {today.get("requests", 0)}건 ${today.get("usd", 0):.4f} · 최근 {len(paid)}일 ${cost:.4f}'
                     + (f' → {WHAT[base]} {shown}' if shown is not None and not kind.endswith(':measure') else ''))
        if kind in ('benefit', 'subscription', 'festival', 'grocery'):
            end = _kst_day(data['generated_at']) if data.get('generated_at') else date.fromisoformat(last['day'])
            successes, known, streak = _pick_history(week, kind, end)
            rate = f'{successes}/{known} ({successes / known:.0%})' if known else '미확인'
            facts.append(f'{kind} 최근 {IDLE_DAYS}일 유료 추천 표시율 {rate} · 연속 미노출 {streak}일')
            if check_visibility and shown == 0 and (streak >= 3 or (known == IDLE_DAYS and successes * 2 < known)):
                found.append(Finding('warn', 'AI', f'{kind}: 최근 {IDLE_DAYS}일 유료 추천 표시율 {rate} · '
                                     f'{streak}일 연속 비용을 썼지만 추천이 표시되지 않았습니다'))
        elif check_visibility and shown == 0 and len(paid) >= IDLE_DAYS and not kind.endswith(':measure'):
            found.append(Finding('warn', 'AI', f'{kind}: {len(paid)}일 동안 ${cost:.4f}를 썼지만 오늘 공개본에 보이는 결과({WHAT[base]})가 없습니다'))
    # Phase F (2026-11-25): the AI review of the published page. Findings are warnings for a person to look at;
    # they never fail the report on their own, and the model never decides anything here.
    review = last.get('ops_review') or {}
    # 2026-12-01: ten rows of findings (all wrong that day) buried the other warnings. One warning with the count
    # and the first three; the full list stays in ai-usage.json and the AI run's Actions summary.
    shown = review.get('findings') or []
    screened = sum((review.get('screened') or {}).values()) if isinstance(review.get('screened'), dict) else 0
    if shown:
        top = ' · '.join(f'{f.get("ref")} {f.get("field")} {f.get("issue")} “{f.get("quote")}”' for f in shown[:3])
        found.append(Finding('warn', 'AI 점검', f'AI 공개 화면 점검 지적 {len(shown)}개'
                             + (f'(코드가 오탐으로 버린 {screened}개 제외)' if screened else '') + f': {top}'))
    elif screened:
        facts.append(f'AI 공개 화면 점검: 지적 {screened}개 모두 코드가 오탐으로 버림')
    if review.get('status') == 'partial':
        found.append(Finding('warn', 'AI 점검', f'인용 검증에서 지적 {review["invalid"]}건 제외 · {review["errors"]}'))
    elif review and review.get('status') not in ('completed', 'no_entries', 'already_tried'):
        found.append(Finding('warn', 'AI 점검', f'AI 공개 화면 점검 상태: {review.get("status")} {review.get("errors") or ""}'.rstrip()))
    corpus = last.get('gate_corpus') or {}
    if corpus and corpus.get('status') != 'ok':
        found.append(Finding('warn', 'AI', f'게이트 회귀 묶음 상태: {corpus.get("status")}'))
    elif corpus:
        facts.append(f'게이트 재생: 사례 {corpus.get("records")}건 · 그대로 {corpus.get("unchanged")} · 공개→보류 {corpus.get("publish_to_held")}'
                     f' · 보류→공개 {corpus.get("held_to_publish")}')
        moved = (corpus.get('publish_to_held') or 0) + (corpus.get('held_to_publish') or 0)
        if moved:
            found.append(Finding('warn', 'AI', f'지금 코드가 자동 공개 판정 {moved}건을 바꿉니다(공개→보류 {corpus.get("publish_to_held")}, '
                                              f'보류→공개 {corpus.get("held_to_publish")}). 새 사유 {corpus.get("reasons_added")}'))
    return found, facts


def _known_failing():
    """Source ids whose sources/<id>.json says the failure is already known; their streaks are not news."""
    names = set()
    for path in sorted((Path(__file__).resolve().parents[1] / 'sources').glob('*.json')):
        try:
            if json.loads(path.read_text(encoding='utf-8'))['monitoring']['expect'] == 'known_failing':
                names.add(path.stem)
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return names


# The encrypted state files share one cap (cloud_state.MAX_CIPHER). 2026-11-25: the runtime reached 98%, and a run
# that grows past the cap cannot save what it already paid for.
from .cloud_state import MAX_CIPHER as STATE_CAP  # 16 MiB since 2026-11-29
STATE_ERROR, STATE_WARN = tuning.value('quality.state_error_share'), tuning.value('quality.state_warn_share')
# Right after collection, before the AI run, these are still yesterday's or not there yet (2026-11-25: the
# post-collection report failed on a hidden grocery pick and empty topic cards that the AI run then filled).
AI_SECTIONS = {'festival', 'benefit', 'subscription', 'grocery', '주제', 'AI 점검'}


# The AI run starts no paid work when the packed runtime is above age_state.PREFLIGHT_PACKED (7.5 MiB until 2026-11-29, now 15 MiB; 93.75% of the
# cap). 2026-11-29: the runtime was 7,856,503 bytes, 8 KB under it, and the report only warned (94% < 95%). The
# encrypted size is a few hundred bytes above the packed one, so it errs on the early side. One day of growth
# (about 0.5 MiB on 11-28 and 11-29) is added so the error comes the day before a run is blocked.
from .age_state import PREFLIGHT_PACKED as RUNTIME_PREFLIGHT  # 15 MiB since 2026-11-29
RUNTIME_DAILY_GROWTH = 512 * 1024


def _state(sizes):
    found, facts = [], []
    for name, size in sorted((sizes or {}).items()):
        if not isinstance(size, int):
            continue
        share = size / STATE_CAP
        facts.append(f'{name}: {size / 1024 / 1024:.2f} MiB ({share:.0%} of {STATE_CAP // 1024 // 1024} MiB)')
        if name == 'ai-runtime.age' and size + RUNTIME_DAILY_GROWTH >= RUNTIME_PREFLIGHT:
            found.append(Finding('error', '상태', f'{name} 가 {size / 1024 / 1024:.2f} MiB입니다. 하루 증가분을 더하면 사전 검사 '
                                                 f'한도 {RUNTIME_PREFLIGHT / 1024 / 1024:g} MiB를 넘어 다음 AI 실행이 유료 작업을 시작하지 못할 수 있습니다'))
        elif share >= STATE_ERROR:
            found.append(Finding('error', '상태', f'{name} 가 상한의 {share:.0%}입니다. 다음 AI 실행이 저장하지 못할 수 있습니다'))
        elif share >= STATE_WARN:
            found.append(Finding('warn', '상태', f'{name} 가 상한의 {share:.0%}입니다'))
    return found, facts


def _runtime_parts(usage, top=3):
    """The largest parts of the runtime from the last AI day (cloud_daily.runtime_report, 2026-11-27)."""
    days = (usage or {}).get('days') or []
    runtime = days[-1].get('runtime') if days and isinstance(days[-1], dict) else None
    groups = runtime.get('groups') if isinstance(runtime, dict) else None
    if not isinstance(groups, list) or not groups:
        return []
    parts = ', '.join(f'{g.get("group")} {int(g.get("packed") or 0) / 1024 / 1024:.2f} MiB'
                      for g in groups[:top] if isinstance(g, dict))
    return [f'실행 상태 큰 부분({days[-1].get("day")}, 압축 추정): {parts}']


def _ai_dependent(finding):
    return finding.section in AI_SECTIONS or (finding.section == '공개' and '_pick' in finding.message)


def subscription_facts(data, now):
    """조회 성공·가격 누락·거래 유형을 분리해 추가 확인할 공고를 찾는다."""
    from .subscriptions import sanitize
    bundle = sanitize(data.get('subscriptions'), now)
    if bundle is None:
        return ['청약 가격 집계 보류 · 유효한 최신 청약 목록을 확인할 수 없습니다']
    items = bundle['items']
    detailed = [i for i in items if i['detail'] == 'checked']
    units = [t for i in detailed for t in i['types']]
    priced = sum(t['price'] is not None for t in units)
    paired = Counter(t['trade']['kind'] for i in detailed if i['trade_status'] == 'checked'
                     for t in i['types'] if t['price'] is not None and t['trade'])
    unpriced = [i for i in detailed if any(t['price'] is None for t in i['types'])]
    missing = sum(i['trade_status'] != 'checked' for i in detailed)
    facts = [
        f'청약 {len(items)}곳 · 상세 조회 실패 {len(items)-len(detailed)}곳 · 상세 확인분 중 실거래 조회 미확인 {missing}곳',
        f'청약 주택형 {len(units)}개 중 공급금액 확인 {priced}개 · 같은 면적 구간에서 금액과 거래가 모두 있는 주택형 '
        f'매매 {paired["매매"]}개 / 분양권 {paired["분양권"]}개 / 입주권 {paired["입주권"]}개',
    ]
    if unpriced:
        ids = ', '.join(i['id'] for i in unpriced[:10])
        facts.append(f'주택형별 공급금액 누락 {len(unpriced)}곳 · 확인할 공고 번호(최대 10곳) {ids}')
    return facts


def source_facts(data, now):
    """공개 URL·대기 후보의 경과일만 집계한다. 후보 본문과 식별자는 출력하지 않는다."""
    today = now.astimezone(KST).date()
    visible = Counter({source: 0 for source in (data.get('source_health') or {})})
    for source, _ in {(i.get('source'), i.get('url')) for i in data.get('items', []) if i.get('url')}:
        visible[source] += 1
    waiting = Counter()
    retained = Counter()
    snapshot = datetime.fromisoformat(data.get('generated_at') or now.isoformat())
    oldest = {}
    for row in data.get('review_queue') or []:
        source = row.get('source')
        waiting[source] += 1
        health = (data.get('source_health') or {}).get(source, {})
        try:
            if health.get('consecutive_failures') and operations.absent_without_deadline(row, snapshot):
                retained[source] += 1
            age = (today - _kst_day(row.get('first_seen_at'))).days
        except (ValueError, TypeError):
            continue
        if age >= 0:
            oldest[source] = max(oldest.get(source, 0), age)
    facts = []
    for source in sorted(k for k in set(visible) | set(waiting) if isinstance(k, str) and re.fullmatch('[a-z0-9_-]+', k)):
        health = (data.get('source_health') or {}).get(source, {})
        failures = health.get('consecutive_failures', 0)
        try:
            success = datetime.fromisoformat(health.get('last_success_at')).astimezone(KST).isoformat(timespec='minutes')
        except (ValueError, TypeError):
            success = '미확인'
        age = f'{oldest[source]}일' if source in oldest else '미확인'
        facts.append(f'{source} · 공개 URL {visible[source]}건 · 검토 큐 {waiting[source]}건'
                     f' · 최초 관측 후 최장 {age} · 연속 실패 {failures}회 · 마지막 성공 {success}'
                     f' · 검토 대상 {waiting[source]-retained[source]}건 · 장애 보존 {retained[source]}건')
    if waiting:
        total, kept = sum(waiting.values()), sum(retained.values())
        facts.append(f'검토 큐 합계 {total}건 · 검토 대상 {total-kept}건 · 장애 보존 {kept}건')
    return facts


def report(data, now=None, previous=None, usage=None, sizes=None, stage='final', *, same_day=(), check_missing_festivals=False):
    """(findings, facts) for a public briefing; findings are Finding(level, section, message).
    stage='collection' leaves out what only the AI run fills in (picks, topic cards)."""
    now = now or datetime.now(timezone.utc)
    base = live_check.check(data, before=previous, now=now)
    known = _known_failing()
    warnings = [w for w in base.warnings if not any(w.startswith(f'출처 {name} ') for name in known)]
    found = [Finding('error', '공개', f) for f in base.failures] + [Finding('warn', '공개', w) for w in warnings]
    for part in (_sections, _items, _picks, _topics_and_festivals):
        try:
            found += part(data, now)
        except Exception as error:
            found.append(Finding('error', '리포트', f'{part.__name__} 검사 실패: {type(error).__name__}'))
    festival_facts = []
    try:
        found += _missing_festivals(data, previous, same_day=same_day,
                                    cancellation_facts=festival_facts if check_missing_festivals else None)
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        found.append(Finding('warn', '리포트', f'축제 목록 비교 실패: {type(error).__name__}'))
    facts = list(base.facts) + festival_facts + subscription_facts(data, now)
    try:
        facts += source_facts(data, now)
    except (TypeError, AttributeError, ValueError) as error:
        found.append(Finding('warn', '리포트', f'출처 기여 집계 실패: {type(error).__name__}'))
    try:
        more, ai_facts = _ai_value(data, usage, check_visibility=stage != "collection")
        found += more
        facts += ai_facts
    except Exception as error:
        found.append(Finding('warn', '리포트', f'AI 기여 검사 실패: {type(error).__name__}'))
    more, state_facts = _state(sizes)
    found += more
    facts += state_facts + _runtime_parts(usage)
    if stage == 'collection':
        found = [f for f in found if not _ai_dependent(f)]
        facts.append('수집 직후 단계: AI 추천·주제 카드는 AI 실행 뒤 정기 리포트에서 검사합니다')
    return found, facts


def markdown(findings, facts):
    errors = [f for f in findings if f.level == 'error']
    lines = ['## 결과물 품질 리포트', '',
             f'결과: **{"실패" if errors else "통과"}** · 오류 {len(errors)} · 경고 {len(findings) - len(errors)}', '']
    lines += [f'- {fact}' for fact in facts]
    if findings:
        lines += ['', '| 수준 | 영역 | 내용 |', '|---|---|---|']
        lines += [f'| {"❌ 오류" if f.level == "error" else "⚠️ 경고"} | {f.section} | {f.message} |'
                  for f in sorted(findings, key=lambda f: f.level != 'error')]
    return '\n'.join(lines) + '\n'


def _git_json(ref, path='briefing.json'):
    return json.loads(subprocess.run(['git', 'show', f'{ref}:{path}'], check=True, capture_output=True).stdout)


def usage_from_git(ref):
    try:
        return _git_json(ref, 'ai-usage.json')
    except (subprocess.CalledProcessError, ValueError):
        return None


def sizes_from_git(ref, names=('ai-runtime.age', 'ai-corpus.age')):
    sizes = {}
    try:  # the response cache shards (2026-11-27) each have the same cap (cloud_state.MAX_CIPHER)
        listed = subprocess.run(['git', 'ls-tree', '--name-only', ref], check=True, capture_output=True, text=True).stdout
        names = tuple(names) + tuple(sorted(n for n in listed.split() if re.fullmatch(r'ai-responses-20\d\d-\d\d[ab][.]age', n)))
    except subprocess.CalledProcessError:
        pass
    for name in names:
        try:
            sizes[name] = int(subprocess.run(['git', 'cat-file', '-s', f'{ref}:{name}'], check=True,
                                             capture_output=True, text=True).stdout)
        except (subprocess.CalledProcessError, ValueError):
            continue
    return sizes


def from_git(ref):
    """Keep the previous KST day as baseline and also compare intraday festival listings."""
    data = _git_json(ref)
    day = _kst_day(data['generated_at'])
    commits = subprocess.run(['git', 'log', '--format=%H', '-n', '60', ref, '--', 'briefing.json'],
                             check=True, capture_output=True, text=True).stdout.split()
    same_day = []
    for commit in commits[1:]:
        try:
            older = _git_json(commit)
            older_day = _kst_day(older['generated_at'])
            if older_day < day:
                return data, older, same_day
            if older_day == day:
                same_day.extend((older.get('festivals') or {}).get('items') or [])
        except (subprocess.CalledProcessError, KeyError, ValueError):
            continue
    return data, None, same_day


def main(argv=None):
    ap = argparse.ArgumentParser(description='공개 briefing.json 결과물 품질 리포트')
    ap.add_argument('--briefing', help='공개 briefing.json 파일')
    ap.add_argument('--previous', help='비교할 이전 공개본 (선택)')
    ap.add_argument('--git-ref', help='briefing-data 커밋(예: FETCH_HEAD); 이전 날짜 공개본을 이력에서 찾는다')
    ap.add_argument('--usage', help='ai-usage.json 파일 (선택, --git-ref 이면 같은 커밋에서 읽음)')
    ap.add_argument('--now', help='기준 시각 ISO (기본: 지금)')
    ap.add_argument('--stage', choices=('final', 'collection'), default='final',
                    help='collection: 수집 직후(AI 실행 전) — AI 추천·주제 카드 검사를 뺀다')
    ap.add_argument('--check-missing-festivals', action='store_true',
                    help='종료 전 사라진 축제의 한국관광공사 상세에서 취소 확인 (robots 포함 최대 5회)')
    args = ap.parse_args(argv)
    same_day = []
    try:
        usage, sizes = None, None
        if args.git_ref:
            data, previous, same_day = from_git(args.git_ref)
            usage = usage_from_git(args.git_ref)
            sizes = sizes_from_git(args.git_ref)
        else:
            with open(args.briefing, encoding='utf-8') as f:
                data = json.load(f)
            previous = None
            if args.previous:
                with open(args.previous, encoding='utf-8') as f:
                    previous = json.load(f)
            if args.usage:
                with open(args.usage, encoding='utf-8') as f:
                    usage = json.load(f)
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        print(f'briefing 을 읽지 못했습니다: {type(error).__name__}')
        return 1
    now = datetime.fromisoformat(args.now) if args.now else None
    findings, facts = report(data, now, previous, usage, sizes, args.stage, same_day=same_day,
                             check_missing_festivals=args.check_missing_festivals)
    text = markdown(findings, facts)
    print(text)
    summary = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary, 'a', encoding='utf-8') as f:
            f.write(text)
    return 1 if any(f.level == 'error' for f in findings) else 0


if __name__ == '__main__':
    sys.exit(main())
