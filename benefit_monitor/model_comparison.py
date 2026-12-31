"""Read-only comparisons of regular AI runs. No prompts, credentials or provider calls."""
from collections import defaultdict
from datetime import date, timedelta
import json
from pathlib import Path

from .ai_providers import HAIKU, LUNA, provider_for
from .trial_budget import WEB_SEARCH_MICRODOLLARS

SWITCH = '2027-01-01'
REPORT = 'ai-comparison.md'
PICKS = ('benefit', 'festival', 'grocery', 'subscription')
WINDOWS = (7, 30, 90)
CHECKPOINTS = (7, 14, 30)


def metrics(rows, runs):
    """Only aggregate completed, newly charged drafts that have a local verdict."""
    valid = checked = measured = elapsed = checked_cost = 0
    duplicates = numbers = 0
    for row in rows:
        if row['status'] != 'completed':
            continue
        folder = Path(runs) / row['id']
        try:
            meta = json.loads((folder / 'metadata.json').read_text())
            verdict = json.loads((folder / 'validation.json').read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(meta, dict) or not isinstance(verdict, dict) or type(verdict.get('valid')) is not bool:
            continue
        checked += 1
        valid += verdict['valid'] and not (folder/'rejected-result.json').exists()
        checked_cost += row['charged_microdollars']
        codes = [c for c in (verdict.get('errors') or []) if isinstance(c, str)]
        duplicates += 'picks_duplicate' in codes
        numbers += any(c in ('summary_number', 'number', 'free') for c in codes)
        ms = meta.get('response_ms')
        if type(ms) is int and ms >= 0:
            elapsed += ms
            measured += 1
    return dict(checked=checked, valid=valid, check_cost=checked_cost,
                measured=measured, elapsed=elapsed, duplicates=duplicates, numbers=numbers)


def sample(day, model, kinds, review=None, measurements=None):
    date.fromisoformat(day)
    provider_for(model)
    picks = [v['shown'] for k,v in kinds.items() if k in PICKS and type(v.get('shown')) is bool]
    row = dict(day=day, model=model, requests=sum(v['requests'] for v in kinds.values()),
               failed=sum(v['failed'] for v in kinds.values()),
               cost=sum(round(v['usd'] * 1_000_000) for v in kinds.values()),
               searches=sum(v['web_searches'] for v in kinds.values()),
               shown=sum(picks), known=len(picks))
    if measurements is not None:
        for field in ('checked', 'valid', 'check_cost', 'measured', 'elapsed', 'duplicates', 'numbers'):
            value = measurements[field]
            if type(value) is not int or value < 0:
                raise ValueError('invalid aggregate')
            row[field] = value
    if review and review.get('status') == 'completed':
        findings = review.get('findings', [])
        row['date_flags'] = sum(f.get('issue') in ('ended_or_stale','date_mismatch') for f in findings)
    return row


def history(data):
    if 'model_runs' in data:
        return data['model_runs']
    # The cutover date only identifies the 31 original records, never future switches.
    return [sample(d['day'], HAIKU if d['day'] < SWITCH else LUNA, d['kinds'], d.get('ops_review'))
            for d in data['days'] if d['day'] <= SWITCH and d['kinds']]


def append(previous, current, run):
    """Keep pre-transition data and the first 30 days, plus 180 rolling calendar days."""
    cutoff = (date.fromisoformat(current['day']) - timedelta(days=179)).isoformat()
    frozen_end = (date.fromisoformat(SWITCH) + timedelta(days=29)).isoformat()
    return [r for r in previous if r['day'] <= frozen_end or r['day'] >= cutoff] + [current | {'run':run}]


def stats(rows):
    def total(key):
        return sum(r.get(key, 0) for r in rows)
    days = len({r['day'] for r in rows})
    cost = total('cost') / 1_000_000
    return dict(days=days, cost=cost, daily=cost/days if days else None,
                **{k:total(k) for k in ('requests','failed','searches','checked','valid','check_cost',
                                         'shown','known','elapsed','measured','date_flags','duplicates','numbers')},
                deployments=sum('deployed' in r for r in rows), deployed=total('deployed'))


def window(rows, model, end, size):
    start = (date.fromisoformat(end) - timedelta(days=size-1)).isoformat()
    return stats([r for r in rows if r['model'] == model and start <= r['day'] <= end])


def rate(n, d):
    return f'{n}/{d} ({n/d:.1%})' if d else '—'


def money(value):
    return f'${value:.6f}' if value is not None else '—'


def change(before, after):
    return f'{after/before-1:+.1%}' if before and after is not None else '—'


def dashboard(rows):
    if not rows:
        return '## AI 모델 비교\n\n기록이 없습니다.\n'
    for r in rows:
        provider_for(r['model'])
        date.fromisoformat(r['day'])
    end = rows[-1]['day']
    active = rows[-1]['model']
    index = len(rows)-1
    while index and rows[index-1]['model'] == active:
        index -= 1
    first = date.fromisoformat(rows[index]['day'])
    elapsed = (date.fromisoformat(end)-first).days + 1
    latest = window(rows, active, end, 7)
    lines = ['# AI 모델 운영 비교', '',
             f'**{end} KST** · `{active}` · 전환 {elapsed}일차 · 정규 실행 기준', '',
             f'최근 7일 중 {latest["days"]}일 관측 · 일평균 {money(latest["daily"])} · '
             f'같은 사용량이 30일 이어지면 **${latest["daily"]*30:.2f}**', '']
    if index:
        old = rows[index-1]['model']
        lines += [f'## 전환 전후 · {old} → {active}', '',
                  '전환 직전과 직후의 같은 길이 달력 구간을 비교합니다. 관측이 빠진 날은 평균에서 제외합니다.', '',
                  '| 구간 | 이전 관측 | 이후 관측 | 이전 일평균 | 이후 일평균 | 변화 | 상태 |',
                  '|---|---:|---:|---:|---:|---:|---|']
        for n in CHECKPOINTS:
            a = window(rows[:index], old, (first-timedelta(days=1)).isoformat(), n)
            b = window(rows[index:], active, (first+timedelta(days=n-1)).isoformat(), n)
            complete = a['days'] == b['days'] == n
            status = '완료' if complete else ('관측 부족' if elapsed >= n else '집계 중')
            delta = change(a['daily'],b['daily']) if complete else '—'
            lines.append(f"| {n}일 | {a['days']}/{n} | {b['days']}/{n} | {money(a['daily'])} | "
                         f"{money(b['daily'])} | {delta} | {status} |")
        if elapsed <= 30:
            dates = {r['day'] for r in rows[:index] if r['model'] == old}
            missing = [(first-timedelta(days=i)).isoformat() for i in range(30,0,-1)
                       if (first-timedelta(days=i)).isoformat() not in dates]
            if missing and len(missing) <= 7:
                lines += ['', '전환 전 30일 중 미관측일은 ' + ', '.join(missing) + '입니다.']
        lines += ['', '비용과 안정성 표는 기준일까지의 최근 기간입니다. 전환 직전 구간과 날짜가 다릅니다.', '']
    lines += ['## 비용과 안정성', '',
              '| 기간 | 모델 | 관측일 | 요청 | 실패율 | 검색 | 총비용 | 요청당 | 검색 호출료 제외 |',
              '|---|---|---:|---:|---:|---:|---:|---:|---:|']
    quality = ['## 검증과 추천 노출', '',
               '| 기간 | 모델 | 검증 통과 | 통과 1건당 | 추천 표시 | 배포 성공 | 평균 응답 | 응답 표본 |',
               '|---|---|---:|---:|---:|---:|---:|---:|']
    for n in WINDOWS:
        for model in sorted({r['model'] for r in rows}):
            s = window(rows,model,end,n)
            if not s['days']:
                continue
            prefix = f'| {n}일 | {model} |'
            per = s['cost']/s['requests'] if s['requests'] else None
            base = s['cost'] - s['searches'] * WEB_SEARCH_MICRODOLLARS / 1_000_000
            lines.append(f"{prefix} {s['days']} | {s['requests']} | {rate(s['failed'],s['requests'])} | "
                         f"{s['searches']} | {money(s['cost'])} | {money(per)} | {money(base)} |")
            unit = s['check_cost']/1_000_000/s['valid'] if s['valid'] else None
            latency = f"{s['elapsed']/s['measured']/1000:.2f}초" if s['measured'] else '—'
            quality.append(f"{prefix} {rate(s['valid'],s['checked'])} | {money(unit)} | "
                           f"{rate(s['shown'],s['known'])} | {rate(s['deployed'],s['deployments'])} | {latency} | {s['measured']} |")
    lines += ['', *quality, '', '## 최근 14개 관측일', '',
              '| 날짜 | 모델 | 요청 | 비용 | 검색 | 추천 중복 | 날짜 의심 | 숫자·요금 위반 |',
              '|---|---|---:|---:|---:|---:|---:|---:|']
    groups = defaultdict(list)
    for r in rows:
        groups[r['day'],r['model']].append(r)
    recent = sorted({day for day,_ in groups})[-14:]
    for (day,model), group in sorted(groups.items(),reverse=True):
        if day not in recent:
            continue
        s = stats(group)
        lines.append(f"| {day} | {model} | {s['requests']} | {money(s['cost'])} | {s['searches']} | "
                     f"{s['duplicates'] if s['checked'] else '—'} | {s['date_flags'] if any('date_flags' in r for r in group) else '—'} | "
                     f"{s['numbers'] if s['checked'] else '—'} |")
    lines += ['', '## 읽는 법', '',
              '- 비용은 정규 실행과 사후 점검에서 정산된 금액입니다. 별도 호환성 시험과 미정산 예약은 제외합니다. 공급자 청구액은 다를 수 있습니다.',
              '- 검색 호출료를 뺀 금액에도 검색 결과 토큰 비용은 남습니다. 요청 구성과 검색량이 달라 모델 성능을 단정할 수 없습니다.',
              '- 검증은 판정 기록이 있는 새 초안 기준입니다. 통과 1건당 비용은 탈락분을 포함한 검증 대상 비용을 통과 수로 나눕니다. 응답 시간은 해당 요청의 전송부터 수신까지입니다.',
              '- 추천 표시는 공개용 스냅샷에서 확인한 AI 추천 비율입니다. 배포 성공은 다음 집계부터 스냅샷이 일치하는 운영 배포 검증 결과만 셉니다. 사용자 만족도는 측정하지 않습니다.',
              '- 중복과 숫자·요금은 검증 코드가 잡은 초안 수입니다. 날짜는 화면 점검의 종료·불일치 의심 건수로 오탐이 가능합니다.',
              '- — 표시는 미측정 또는 비교 대기입니다. 2027-01-01까지의 모델은 전환일로 구분했고 이후에는 실행 모델을 기록합니다.', '']
    return '\n'.join(lines)


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('usage', type=Path)
    parser.add_argument('--balance',type=float,help='조회 시점 잔액(USD), 로컬 계산용')
    args = parser.parse_args()
    rows = history(json.loads(args.usage.read_text()))
    print(dashboard(rows))
    if args.balance is not None and rows:
        if not 0 <= args.balance < float('inf'):
            parser.error('잔액은 0 이상 유한한 값이어야 합니다.')
        last = rows[-1]
        daily = window(rows,last['model'],last['day'],7)['daily']
        print(f'잔액 소진까지 약 {args.balance/daily:.1f}일' if daily else '잔액 소진일 추정 불가')


if __name__ == '__main__':
    main()
