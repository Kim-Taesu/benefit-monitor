import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from benefit_monitor.source_check import evaluate

NOW = datetime(2026, 11, 7, 1, 0, tzinfo=ZoneInfo('Asia/Seoul'))


def source(sid, expect='working'):
    return dict(id=sid, status='active', monitoring=dict(expect=expect))


def briefing(statuses, districts=('checked',), at=NOW - timedelta(minutes=20), **extra):
    data = dict(status='partial', source_report_at=at.isoformat(),
                coverage=dict(sources=[dict(source=k, status=v) for k, v in statuses.items()],
                              districts=[dict(name=f'구{i}', status=s) for i, s in enumerate(districts)]),
                source_health={k: dict(consecutive_failures=3, error_category='timeout') for k, v in statuses.items() if v == 'failed'})
    data.update(extra)
    return data


DEFS = [source('seoul'), source('seven', 'known_failing'), source('kt', 'manual')]


class SourceCheckTests(unittest.TestCase):
    def test_recovery_live_version_health_and_partial_warning(self):
        from copy import deepcopy
        from benefit_monitor.recovery_publish import verify_live
        data = briefing({'government':'checked','eshare':'failed'}, generated_at=NOW.isoformat(),
                        coverage_incomplete=True, valid_through=(NOW+timedelta(hours=5)).isoformat(),
                        items=[dict(display_until=(NOW+timedelta(hours=1)).isoformat())],
                        groceries=dict(produce=dict(items=[{}]), meat=dict(items=[{}])))
        data['source_health']['government'] = dict(last_success_at=NOW.isoformat())
        verify_live(data, deepcopy(data), NOW)
        for change in [dict(coverage_incomplete=False), dict(source_health={}), dict(status='collection_failed'),
                       dict(generated_at=(NOW-timedelta(minutes=1)).isoformat())]:
            with self.assertRaises(ValueError):
                verify_live(data, dict(data, **change), NOW)
        with self.assertRaises(ValueError):
            verify_live(data, data, NOW+timedelta(hours=2))

    def test_other_run_or_later_collection_cannot_pass(self):
        data = briefing({'seoul':'checked'}, run_id='123')
        def check(run_id, end):
            return evaluate([source('seoul')], data, NOW, run_id=run_id, finished_at=end)[0]
        self.assertFalse(check('123', NOW))
        self.assertTrue(check('124', NOW))
        self.assertTrue(check('123', NOW - timedelta(minutes=25)))

    def test_unrelated_or_invalid_report_cannot_trigger_incidents(self):
        ids = ['government', 'mafra_press', 'mss_press', 'mof_press', 'mmca', 'eshare']
        data = briefing(dict.fromkeys(ids, 'failed'), run_id='123')
        for overrides in ({'run_id':'124'}, {'started_at':NOW}, {'finished_at':NOW-timedelta(hours=1)}):
            errors, warnings, rows = evaluate(list(map(source, ids)), data, NOW, timeout_groups={'group':ids}, **overrides)
            self.assertEqual(len(errors), 1)
            self.assertIn('report_mismatch', errors[0])
            self.assertEqual((warnings, rows), ([], []))
        for stamp in (None, 'bad', '2027-01-01', (NOW + timedelta(minutes=1)).isoformat()):
            errors, warnings, rows = evaluate([], dict(data, source_report_at=stamp), NOW)
            self.assertTrue(errors)
            self.assertEqual((warnings, rows), ([], []))

    def test_expected_failures_and_manual_sources_pass(self):
        errors, warnings, rows = evaluate(DEFS, briefing(dict(seoul='checked', seven='failed', kt='not_connected')), NOW)
        self.assertEqual((errors, warnings), ([], []))
        self.assertEqual([r['status'] for r in rows], ['checked', 'failed', 'not_connected'])

    def test_working_source_failure_breaks_with_category_only(self):
        errors, _, _ = evaluate(DEFS, briefing(dict(seoul='failed', seven='failed', kt='not_connected')), NOW)
        self.assertEqual(errors, ['seoul: expected working, got failed (timeout, 3 in a row)'])

    def test_cached_is_ok_and_missing_source_fails(self):
        errors, _, _ = evaluate(DEFS, briefing(dict(seoul='cached', kt='not_connected')), NOW)
        self.assertEqual(errors, [])
        errors, _, _ = evaluate(DEFS + [source('emart24_events')], briefing(dict(seoul='checked', kt='not_connected')), NOW)
        self.assertEqual(errors, ['emart24_events: expected working, got not_reported'])

    def test_recovered_known_failure_warns(self):
        _, warnings, _ = evaluate(DEFS, briefing(dict(seoul='checked', seven='checked', kt='not_connected')), NOW)
        self.assertEqual(warnings, ['seven: known failure recovered; set monitoring.expect to working'])

    def test_district_failure_and_stale_or_failed_report_break(self):
        errors, _, _ = evaluate(DEFS, briefing(dict(seoul='checked', kt='not_connected'), districts=('checked', 'failed')), NOW)
        self.assertEqual(errors, ['seoul districts not collected: 구1'])
        old = briefing(dict(seoul='checked', kt='not_connected'), at=NOW - timedelta(hours=31))
        self.assertTrue(any('older than 30h' in e for e in evaluate(DEFS, old, NOW)[0]))
        before = briefing(dict(seoul='checked', kt='not_connected'), at=NOW - timedelta(hours=2))
        self.assertTrue(any('predates' in e for e in evaluate(DEFS, before, NOW, started_at=NOW - timedelta(hours=1))[0]))
        failed = briefing({}, status='collection_failed', source_report_at=None)
        self.assertTrue(any('collection_failed' in e for e in evaluate(DEFS, failed, NOW)[0]))


class TimeoutClusterTests(unittest.TestCase):
    def test_only_all_six_failed_timeouts_trigger_cluster(self):
        ids = ['government', 'mafra_press', 'mss_press', 'mof_press', 'mmca', 'eshare']
        defs = [source(k) for k in ids] + [dict(source('extra'), collect={'network': {'diagnostics': True}})]
        groups = {'public_sources': ids}
        report = briefing(dict.fromkeys(ids, 'failed') | {'extra': 'checked'})
        errors, warnings, _ = evaluate(defs, report, NOW, timeout_groups=groups)
        self.assertEqual(len(errors), 6)
        self.assertTrue(any('6개 출처' in w for w in warnings))
        report['source_health']['eshare']['error_category'] = 'tls'
        self.assertFalse(evaluate(defs, report, NOW, timeout_groups=groups)[1])


if __name__ == '__main__':
    unittest.main()
