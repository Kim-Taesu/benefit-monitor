"""Daily AI operations review of the published briefing (approved 2026-11-25, improvement phase F).

People kept finding what was wrong by reading the page (a 청약 summary naming a step that had ended, a
"29일까지" summary with a 26th display limit, an organisation-only notice shown as a benefit). The rule-based
quality report catches the patterns already known; this asks the model once a day, after publication, to
read the public page as a visitor would and point at what looks wrong.

- Input: a compact view the code builds from the public briefing.json only (no private data, no profile).
- Output: findings of {ref, field, quote, issue}. `quote` must be copied from that entry's field and `issue`
  is one of ISSUES. There is no free text, so no model sentence is published anywhere.
- Use: report only. Findings become warnings in ai-usage.json and the quality report; they never change
  what is published, held or shown.
"""
from datetime import date
import hashlib
import json
from pathlib import Path
import re

from .ai_review import invoke
from .official_reader import project_path
from .store import load, save, save_text

TRIAL_RUNS = Path(__file__).resolve().parents[1] / '.tools/claude-trial/live/runs'
FOLDER = 'ops_review'
ISSUES = ('ended_or_stale', 'date_mismatch', 'not_for_individuals', 'contradiction', 'wrong_section',
          'duplicate', 'misleading_text')
MAX_FINDINGS = 10
QUOTE_MIN, QUOTE_MAX = 2, 120
MAX_TEXT = 300
LIMITS = dict(item=40, festival=20, subscription=25, health=30)
PICKS = ('festival_pick', 'benefit_pick', 'subscription_pick', 'grocery_pick')


def _text(value):
    return str(value or '')[:MAX_TEXT]


# Days counted by the code (2026-12-01: the first answer that passed had 10 findings, all wrong, mostly "ended" on
# dates still ahead). The model reads these instead of comparing dates; they are not quotable (CODE_FIELDS).
CODE_FIELDS = ('id', 'kind', 'ends_in', 'step_status')
DATE_ONLY = re.compile(r'\s*(\d{4}-\d{2}-\d{2})([T ][0-9:+\-]+)?\s*')


def _day(value):
    try:
        return date.fromisoformat(str(value or '')[:10])
    except ValueError:
        return None


def _ends_in(value, today):
    end = _day(value)
    if end is None:
        return ''
    left = (end - today).days
    return '오늘까지' if left == 0 else f'{left}일 남음' if left > 0 else f'{-left}일 지남'


def _step_status(step, today):
    start, end = _day(step.get('start')), _day(step.get('end'))
    if end is not None and end < today:
        state = '지남'
    elif start is not None and start > today:
        state = f'{(start - today).days}일 뒤 시작'
    elif start is None and end is None:
        state = '날짜 없음'
    else:
        state = '진행 중'
    return f"{step.get('label')} {state}"


def host(data, now):
    """Entries the model may point at, each with an id; None when there is nothing to review."""
    entries = []
    today = now.date()
    for i, row in enumerate((data.get('items') or [])[:LIMITS['item']]):
        entries.append(dict(id=f'item:{i}', kind='혜택', title=_text(row.get('title')), summary=_text(row.get('summary')),
                            conditions=_text(row.get('conditions')), valid_from=_text(row.get('valid_from')),
                            valid_until=_text(row.get('valid_until')), deadline_at=_text(row.get('deadline_at')),
                            fee_status=_text(row.get('fee_status')), ends_in=_ends_in(row.get('valid_until'), today)))
    for key in PICKS:
        pick = data.get(key)
        if isinstance(pick, dict) and pick.get('source') == 'ai':
            lines = ' / '.join(_text(p.get('line') or p.get('menu')) for p in pick.get('picks') or [])
            entries.append(dict(id=f'pick:{key}', kind='AI 추천', summary=_text(pick.get('summary')), lines=_text(lines)))
    for i, row in enumerate(((data.get('festivals') or {}).get('items') or [])[:LIMITS['festival']]):
        entries.append(dict(id=f'festival:{i}', kind='축제', title=_text(row.get('name')), region=_text(row.get('region')),
                            start=_text(row.get('start')), end=_text(row.get('end')), fee_text=_text(row.get('fee_text')),
                            ends_in=_ends_in(row.get('end'), today)))
    for i, row in enumerate(((data.get('subscriptions') or {}).get('items') or [])[:LIMITS['subscription']]):
        steps = ' / '.join(f"{s.get('label')} {s.get('start')}~{s.get('end')}" for s in row.get('steps') or [])
        entries.append(dict(id=f'subscription:{i}', kind='청약', title=_text(row.get('name')),
                            district=_text(row.get('district')), steps=_text(steps),
                            step_status=_text(' / '.join(_step_status(s, today) for s in row.get('steps') or []))))
    for i, row in enumerate((data.get('health_notes') or [])[:LIMITS['health']]):
        entries.append(dict(id=f'health:{i}', kind='보건소', district=_text(row.get('district')), sentence=_text(row.get('sentence'))))
    for i, row in enumerate((data.get('topic_cards') or {}).get('topics') or []):
        entries.append(dict(id=f'topic:{i}', kind='주제 카드', title=_text(row.get('title'))))
    if not entries:
        return None
    return dict(schema_version='ops-review-input-v2', mode='api_agent', synthetic=False, now=now.isoformat(),
                day=now.date().isoformat(), entries=entries)


def model_input(host):
    return {'today': host['day'], 'entries': host['entries']}


def review(draft, host):
    """Error codes; empty means every finding points at a real entry field and quotes it exactly."""
    if not isinstance(draft, dict) or set(draft) != {'findings'} or not isinstance(draft['findings'], list):
        return ['draft_shape']
    findings = draft['findings']
    errors = []
    # Every finding is checked; more than MAX_FINDINGS valid ones are cut to the first MAX_FINDINGS afterwards
    # (2026-11-26: the first run returned more than 10 and the whole answer was thrown away).
    by_id = {e['id']: e for e in host['entries']}
    for f in findings:
        if not isinstance(f, dict) or set(f) != {'ref', 'field', 'quote', 'issue'} \
                or not all(isinstance(f[k], str) for k in f):
            errors.append('finding_shape')
            continue
        entry = by_id.get(f['ref'])
        if entry is None:
            errors.append('unknown_ref')
        elif f['field'] in CODE_FIELDS or f['field'] not in entry:
            errors.append('unknown_field')
        elif not QUOTE_MIN <= len(f['quote']) <= QUOTE_MAX or f['quote'] not in entry[f['field']]:
            # 2026-11-29: the first real answer was thrown away with no hint where. The entry kind comes from the
            # code-made id and the field passed the check above, so no model text is added.
            # 2026-11-30: plus why (_miss), from code-made names only; 11-30 failed in item.valid_until and pick.lines.
            errors.append(f"quote_not_in_field:{f['ref'].split(':', 1)[0]}.{f['field']}:{_miss(f, entry, host)}")
        if f['issue'] not in ISSUES:
            errors.append('unknown_issue')
    return list(dict.fromkeys(errors))


def _squash(text):
    return ''.join(str(text).replace(' / ', ' ').split())


def _miss(finding, entry, host):
    """Why a quote is not in its field, as a code: empty_field, length, spacing (only spaces or the ' / ' line
    breaks differ), other_field=<field of the same entry>, other_entry=<kind of the entry it is in>, or not_found."""
    quote, field = finding['quote'], finding['field']
    if not entry[field]:
        return 'empty_field'
    if not QUOTE_MIN <= len(quote) <= QUOTE_MAX:
        return 'length'
    if _squash(quote) and _squash(quote) in _squash(entry[field]):
        return 'spacing'
    for name, value in entry.items():
        if name not in CODE_FIELDS + (field,) and quote in str(value):
            return 'other_field=' + name
    for other in host['entries']:
        if other is not entry and any(quote in str(v) for k, v in other.items() if k not in CODE_FIELDS):
            return 'other_entry=' + other['id'].split(':', 1)[0]
    return 'not_found'


def screen(findings, host):
    """(kept, dropped counts): findings the code can show to be wrong are dropped before anyone sees them
    (2026-12-01). A quote that is only a date cannot be misleading text, and a date quote of today or later has not
    ended. Everything else stays for a person to judge; nothing here changes the page."""
    today = date.fromisoformat(host['day'])
    kept, dropped = [], {}
    for f in findings:
        match = DATE_ONLY.fullmatch(f['quote'])
        reason = None
        if match and f['issue'] == 'misleading_text':
            reason = 'date_only_quote'
        elif match and f['issue'] == 'ended_or_stale' and _day(match.group(1)) >= today:
            reason = 'date_not_past'
        if reason:
            dropped[reason] = dropped.get(reason, 0) + 1
        else:
            kept.append(f)
    return kept, dropped


def public_findings(draft):
    """The part that may leave the private run: references, enum codes and quotes copied from public data,
    the first MAX_FINDINGS in the model's order (the prompt asks for the surest first)."""
    return [{k: f[k] for k in ('ref', 'field', 'issue', 'quote')} for f in draft['findings'][:MAX_FINDINGS]]


def checked_findings(draft, host):
    """검증한 인용만 보고한다. 형식이 잘못된 응답과 전부 잘못된 지적은 거절한다."""
    errors = review(draft, host)
    if 'draft_shape' in errors:
        return {'status': 'rejected', 'errors': errors}
    rows = draft['findings']
    valid = [f for f in rows if not review({'findings': [f]}, host)] if errors else rows
    if errors and not valid:
        return {'status': 'rejected', 'errors': errors[:20]}
    kept, dropped = screen(valid, host)
    result = {'status': 'completed', 'findings': public_findings({'findings': kept}),
              'total': len(rows), 'screened': dropped}
    if errors:
        result.update(status='partial', invalid=len(rows) - len(valid), errors=errors[:20])
    return result


def refresh(root, now, data, execute=True):
    """At most one paid call a day, after publication; the attempt is stored before the call so a crash cannot
    open a second one. Returns a public-safe summary; never raises."""
    try:
        current = host(data, now)
        if current is None:
            return {'status': 'no_entries'}
        if not execute:
            return {'status': 'not_requested'}
        day = now.date().isoformat()
        state_path = project_path(root, f'cache/{FOLDER}/days.json')
        state = load(state_path, {'days': {}})
        if day in state['days']:
            return {'status': 'already_tried'}
        digest = hashlib.sha256(json.dumps(current, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]
        input_path = project_path(root, f'.tools/ai-{FOLDER}-inputs/{day}-{digest}.json')
        save_text(input_path, json.dumps(current, ensure_ascii=False, separators=(',', ':')))
        state['days'][day] = {'status': 'attempted'}
        save(state_path, state)
        model = invoke(root, 'ops_review', input_path)
        result = {'status': model.get('status') or 'failed'}
        if model.get('reason'):
            # 2026-11-27: a stop before any request showed no cause. safe_reason text, exit code or class name only.
            result['reason'] = str(model['reason'])[:120]
        if model.get('status') in ('validated_draft', 'rejected_draft'):
            folder = TRIAL_RUNS / model['run_id']
            # Only the normalized output has passed the wire envelope check.
            filename = 'result.json' if model['status'] == 'validated_draft' else 'normalized-output.json'
            draft = load(folder / filename, None)
            if draft is None:
                result = {'status': 'rejected', 'errors': ['draft_shape']}
            else:
                result = checked_findings(draft, current)
        state['days'][day].update(status=result['status'], run_id=model.get('run_id'))
        save(state_path, state)
        return result
    except Exception as error:
        return {'status': 'failed', 'reason': type(error).__name__}


def refresh_from_delivery(root, now, execute=True):
    data = load(project_path(root, 'delivery/public/briefing.json'), None)
    if not isinstance(data, dict):
        return {'status': 'no_public_briefing'}
    return refresh(root, now, data, execute)
