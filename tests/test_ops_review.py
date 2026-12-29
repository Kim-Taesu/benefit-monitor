import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from benefit_monitor import ai_usage, ops_review, quality_report, wire_format
from benefit_monitor.store import load, save

NOW = datetime.fromisoformat('2026-11-24T04:10:00+09:00')
DATA = dict(
    items=[dict(title='트레이더스 개점 16주년 고객 감사제', summary='오는 29일까지 인기 먹거리를 특가 판매한다.',
                conditions='신세계포인트 적립 시 할인', valid_from=None, valid_until='2026-11-26', deadline_at=None,
                fee_status='paid')],
    subscription_pick=dict(source='ai', summary='문래 해링턴 플레이스는 특별공급과 1순위를 열어요.',
                           picks=[dict(id='1', line='영등포구 특별공급·1순위')]),
    benefit_pick=dict(source='rule', summary=None, picks=[dict(id='x', line=None)]),
    subscriptions=dict(items=[dict(name='해링턴 플레이스 문래', district='영등포구',
                                   steps=[dict(label='특별공급', start='2026-11-23', end='2026-11-23')])]),
    topic_cards=dict(topics=[dict(title='문화·체험')]))


class HostTests(unittest.TestCase):
    def test_view_is_built_from_public_fields_only(self):
        host = ops_review.host(DATA, NOW)
        ids = [e['id'] for e in host['entries']]
        self.assertEqual(ids, ['item:0', 'pick:subscription_pick', 'subscription:0', 'topic:0'])  # rule picks have no text
        self.assertEqual(host['entries'][2]['steps'], '특별공급 2026-11-23~2026-11-23')
        self.assertEqual(ops_review.model_input(host)['today'], '2026-11-24')
        self.assertIsNone(ops_review.host({}, NOW))


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.host = ops_review.host(DATA, NOW)

    def finding(self, **over):
        return dict(dict(ref='item:0', field='summary', quote='오는 29일까지', issue='date_mismatch'), **over)

    def test_quotes_must_come_from_the_named_field(self):
        self.assertEqual(ops_review.review({'findings': [self.finding()]}, self.host), [])
        self.assertEqual(ops_review.review({'findings': []}, self.host), [])
        cases = {'unknown_ref': self.finding(ref='item:9'), 'unknown_field': self.finding(field='kind'),
                 'quote_not_in_field:item.summary:not_found': self.finding(quote='30일까지'), 'unknown_issue': self.finding(issue='bad'),
                 'finding_shape': dict(self.finding(), note='설명')}
        for code, value in cases.items():
            with self.subTest(code=code):
                self.assertIn(code, ops_review.review({'findings': [value]}, self.host))
        # More than ten valid findings are not an error (2026-11-26); only the first ten leave the run.
        self.assertEqual(ops_review.review({'findings': [self.finding()] * 11}, self.host), [])
        self.assertEqual(len(ops_review.public_findings({'findings': [self.finding()] * 11})), ops_review.MAX_FINDINGS)
        bad = [self.finding()] * 10 + [self.finding(quote='없는 구절')]
        self.assertEqual(ops_review.review({'findings': bad}, self.host), ['quote_not_in_field:item.summary:not_found'])  # all are still checked
        # 2026-11-29: the code names the entry kind and field, never the model's quote.
        odd = self.finding(quote='지어낸 <script> 구절')
        self.assertEqual(ops_review.review({'findings': [odd]}, self.host), ['quote_not_in_field:item.summary:not_found'])
        self.assertEqual(ops_review.review({'findings': [], 'extra': 1}, self.host), ['draft_shape'])

    def test_a_missed_quote_says_why_with_code_made_names_only(self):
        # 2026-11-30: rejected in item.valid_until and pick.lines with no way to tell why.
        cases = {'empty_field': self.finding(field='valid_from', quote='2026-11-26'),
                 'length': self.finding(quote='오'),
                 'spacing': self.finding(quote='오는  29일까지'),
                 'other_field=valid_until': self.finding(quote='2026-11-26'),
                 'other_entry=pick': self.finding(quote='특별공급과 1순위를 열어요'),
                 'not_found': self.finding(quote='어디에도 없는 구절')}
        for reason, value in cases.items():
            with self.subTest(reason=reason):
                errors = ops_review.review({'findings': [value]}, self.host)
                self.assertEqual(errors, [f"quote_not_in_field:item.{value['field']}:{reason}"])
                self.assertNotIn(value['quote'], errors[0])

    def test_wire_round_trip_and_no_free_text(self):
        schema = wire_format.ops_review_wire_schema(None)
        row = schema['properties']['findings']['items']['properties']
        self.assertEqual(list(row), ['ref', 'field', 'quote', 'issue'])  # evidence before the verdict, no note
        wire = dict(wire_version=wire_format.OPS_REVIEW_WIRE, findings=[self.finding()])
        self.assertEqual(wire_format.ops_review_from_wire(wire, self.host), {'findings': [self.finding()]})
        with self.assertRaises(ValueError):
            wire_format.ops_review_from_wire(dict(wire, extra=1), self.host)


class RefreshTests(unittest.TestCase):
    def run_refresh(self, root, model, draft=None):
        calls = []

        def invoke(r, kind, path):
            calls.append(kind)
            self.assertEqual(load(Path(r) / 'cache/ops_review/days.json', {})['days']['2026-11-24']['status'], 'attempted')
            if draft is not None:
                save(Path(r) / 'runs' / 'run1' / 'result.json', draft)
            return model
        with patch.object(ops_review, 'invoke', side_effect=invoke), patch.object(ops_review, 'TRIAL_RUNS', Path(root) / 'runs'):
            result = ops_review.refresh(root, NOW, DATA)
        return result, calls

    def test_one_call_a_day_and_only_public_safe_findings(self):
        with tempfile.TemporaryDirectory(dir=Path(ops_review.__file__).resolve().parents[1]) as tmp:
            good = {'findings': [dict(ref='item:0', field='summary', quote='오는 29일까지', issue='date_mismatch')]}
            result, calls = self.run_refresh(tmp, {'status': 'validated_draft', 'run_id': 'run1'}, good)
            self.assertEqual((calls, result['status']), (['ops_review'], 'completed'))
            self.assertEqual((result['findings'], result['total']), (good['findings'], 1))
            again, calls = self.run_refresh(tmp, {'status': 'validated_draft', 'run_id': 'run1'}, good)
            self.assertEqual((calls, again['status']), ([], 'already_tried'))

    def test_mixed_rejected_run_keeps_only_verified_quotes(self):
        good = dict(ref='item:0', field='summary', quote='오는 29일까지', issue='date_mismatch')
        mixed = {'findings': [dict(good, field='unknown', quote='유출 금지'), good, dict(good, quote='없는 인용')]}
        with tempfile.TemporaryDirectory(dir=Path(ops_review.__file__).resolve().parents[1]) as tmp:
            save(Path(tmp) / 'runs/run1/normalized-output.json', mixed)
            result, calls = self.run_refresh(tmp, {'status':'rejected_draft','run_id':'run1'})
            self.assertEqual(calls, ['ops_review'])
            self.assertEqual(result['status'], 'partial')
            self.assertEqual(result['findings'], [good])
            self.assertEqual(result['invalid'], 2)
            self.assertNotIn('유출 금지', str(result))
            self.assertNotIn('없는 인용', str(result))

    def test_bad_answer_is_rejected_and_failures_never_raise(self):
        with tempfile.TemporaryDirectory(dir=Path(ops_review.__file__).resolve().parents[1]) as tmp:
            bad = {'findings': [dict(ref='item:0', field='summary', quote='지어낸 문장', issue='date_mismatch')]}
            result, _ = self.run_refresh(tmp, {'status': 'validated_draft', 'run_id': 'run1'}, bad)
            self.assertEqual(result, {'status': 'rejected', 'errors': ['quote_not_in_field:item.summary:not_found']})
        with tempfile.TemporaryDirectory(dir=Path(ops_review.__file__).resolve().parents[1]) as tmp:
            result, _ = self.run_refresh(tmp, {'status': 'stopped_before_result', 'run_id': None, 'reason': 'exit_1:KeyError'})
            self.assertEqual(result, {'status': 'stopped_before_result', 'reason': 'exit_1:KeyError'})
            self.assertEqual(ai_usage.markdown({}, None, result).count('멈춘 이유: exit_1:KeyError'), 1)
        with patch.object(ops_review, 'host', side_effect=RuntimeError('boom')):
            self.assertEqual(ops_review.refresh('.', NOW, DATA), {'status': 'failed', 'reason': 'RuntimeError'})


class QualityReportTests(unittest.TestCase):
    def test_findings_are_warnings_only(self):
        usage = dict(days=[dict(day='2026-11-24', kinds={}, total_usd=0, total_requests=1, ops_review=dict(
            status='completed', findings=[dict(ref='item:0', field='summary', issue='date_mismatch', quote='오는 29일까지')]))])
        found, _ = quality_report._ai_value({}, usage)
        self.assertEqual([(f.level, f.section) for f in found], [('warn', 'AI 점검')])
        self.assertIn('오는 29일까지', found[0].message)
        usage['days'][0]['ops_review'] = dict(status='rejected', errors=['quote_not_in_field'])
        found, _ = quality_report._ai_value({}, usage)
        self.assertEqual([f.level for f in found], ['warn'])

    def test_many_findings_are_one_warning_with_the_screened_count(self):
        # 2026-12-01: ten rows of wrong findings buried the other warnings.
        rows = [dict(ref=f'item:{i}', field='summary', issue='date_mismatch', quote=f'구절 {i}') for i in range(5)]
        usage = dict(days=[dict(day='2026-12-01', kinds={}, total_usd=0, total_requests=1, ops_review=dict(
            status='completed', findings=rows, screened={'date_not_past': 3}))])
        found, _ = quality_report._ai_value({}, usage)
        self.assertEqual(len([f for f in found if f.section == 'AI 점검']), 1)
        self.assertIn('지적 5개(코드가 오탐으로 버린 3개 제외)', found[0].message)
        self.assertIn('구절 2', found[0].message)
        self.assertNotIn('구절 3', found[0].message)
        usage['days'][0]['ops_review'] = dict(status='completed', findings=[], screened={'date_only_quote': 2})
        found, facts = quality_report._ai_value({}, usage)
        self.assertEqual([f for f in found if f.section == 'AI 점검'], [])
        self.assertIn('AI 공개 화면 점검: 지적 2개 모두 코드가 오탐으로 버림', facts)


class DayCountTests(unittest.TestCase):
    def test_code_counts_days_and_they_cannot_be_quoted(self):
        data = dict(items=[dict(title='가', summary='나', valid_until='2026-12-05'), dict(title='다', valid_until='2026-11-30'),
                           dict(title='라', valid_until='2026-12-01'), dict(title='마')],
                    subscriptions=dict(items=[dict(name='단지', steps=[
                        dict(label='특별공급', start='2026-11-30', end='2026-11-30'),
                        dict(label='1순위', start='2026-12-01', end='2026-12-01'),
                        dict(label='2순위', start='2026-12-03', end='2026-12-03')])]))
        now = datetime.fromisoformat('2026-12-01T03:46:00+09:00')
        h = ops_review.host(data, now)
        self.assertEqual([e['ends_in'] for e in h['entries'][:4]], ['4일 남음', '1일 지남', '오늘까지', ''])
        self.assertEqual(h['entries'][4]['step_status'], '특별공급 지남 / 1순위 진행 중 / 2순위 2일 뒤 시작')
        bad = dict(ref='item:0', field='ends_in', quote='4일 남음', issue='ended_or_stale')
        self.assertEqual(ops_review.review({'findings': [bad]}, h), ['unknown_field'])

    def test_screen_drops_what_the_code_shows_wrong_and_keeps_the_rest(self):
        # The 11-30 run's findings, as public data shows them on 2026-12-01.
        h = dict(day='2026-12-01', entries=[])
        f = lambda quote, issue, field='valid_until': dict(ref='item:0', field=field, quote=quote, issue=issue)
        findings = [f('2026-12-05', 'ended_or_stale'), f('2026-12-11', 'misleading_text', 'valid_from'),
                    f('2026-12-16T17:00+09:00', 'ended_or_stale', 'deadline_at'), f('2026-11-30', 'ended_or_stale'),
                    f('2026-12-01', 'ended_or_stale'), f('2026-12-04', 'date_mismatch'),
                    f('2026년 12월 10일 장충체육관', 'misleading_text', 'summary')]
        kept, dropped = ops_review.screen(findings, h)
        self.assertEqual(dropped, {'date_not_past': 3, 'date_only_quote': 1})
        self.assertEqual([k['quote'] for k in kept], ['2026-11-30', '2026-12-04', '2026년 12월 10일 장충체육관'])


if __name__ == '__main__':
    unittest.main()
