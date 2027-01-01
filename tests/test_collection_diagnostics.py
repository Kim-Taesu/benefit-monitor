import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

from benefit_monitor import cli, collection_snapshot, eshare_api, groceries, operations, source_check
from benefit_monitor.collectors import public
from benefit_monitor.store import load, save
from test_groceries import NOW, SOURCE, PORK, BEEF, ONION, kamis_page
from test_source_check import source, briefing


class CollectionDiagnosticsTests(unittest.TestCase):
    def test_timeout_preserves_meat_and_records_failure_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            save(root/'sources.yaml', dict(sources=[dict(SOURCE, name='장보기')], max_age_days=7))
            with patch.object(groceries, 'fetch', side_effect=[
                    b'', URLError(TimeoutError('sensitive')), b'', PORK, BEEF]):
                cli.run(root, online=True, now=NOW)
            data = load(root/collection_snapshot.SNAPSHOT, None)
            self.assertNotIn('groceries', data['successful_sources'])
            self.assertEqual(len(data['groceries']['meat']['items']), 3)
            issue, = data['failures']
            self.assertEqual((issue['section'], issue['category'], issue['timeout_stage']),
                             ('produce', 'timeout', 'listing'))
            self.assertNotIn('sensitive', json.dumps(issue))
            cli.run(root, online=True, now=NOW, snapshot=data)
            health = load(root/'cache/operational_state.json', {})['sources']['groceries']
            self.assertEqual(health['consecutive_failures'], 1)
            self.assertEqual(health['error_category'], 'timeout')

    def test_empty_table_bad_columns_and_wrong_day_are_distinct(self):
        events = []
        with patch.object(groceries, 'fetch', side_effect=[
                b'', kamis_page([], '2026.11.08'), kamis_page([ONION]).replace('당일'.encode(), b'X'),
                kamis_page([ONION], '2026.11.05'), kamis_page([ONION], '2026.11.05'),
                b'', PORK, BEEF]):
            result = groceries.collect(SOURCE, NOW, diagnostics=events)
        self.assertEqual(result['produce']['survey_date'], '2026-11-05')
        self.assertEqual([e['result'] for e in events if e['section']=='produce' and e['stage']=='listing'],
                         ['empty_table', 'invalid_columns', 'date_mismatch', 'ok'])
        self.assertTrue(all(e['elapsed_ms'] >= 0 and 'remaining' in e for e in events))

    def test_budget_and_robots_denial_survive_total_failure(self):
        events = []
        with patch.object(groceries, 'fetch', side_effect=[
                b'User-agent: *\nDisallow: /', RuntimeError('budget exhausted')]):
            with self.assertRaises(ValueError):
                groceries.collect(SOURCE, NOW, diagnostics=events)
        self.assertEqual([e['result'] for e in events], ['robots_denied', 'request_budget'])
        issue = groceries.collection_issue(SOURCE, None, events)
        self.assertEqual(issue['causes'], {'produce':['robots_denied'], 'meat':['request_budget']})

    def test_timeout_stages(self):
        museum = dict(collector='mmca_exhibitions', domains=['www.mmca.go.kr'],
                      routes=['https://www.mmca.go.kr/'])
        for stage in ('robots', 'listing'):
            error = URLError(TimeoutError())
            with patch.object(public, 'fetch', side_effect=[error if stage == 'robots' else b'']), \
                    patch('benefit_monitor.collectors.exhibitions.fetch', side_effect=error):
                with self.assertRaises(URLError) as err:
                    public.collect(museum, NOW)
            self.assertEqual(operations.error_info(err.exception)['timeout_stage'], stage)
        for rows, stage in [([], 'listing'), ([[dict(rsrcNo='1', instUrlAddr='https://www.eshare.go.kr/')]], 'detail')]:
            with patch.object(eshare_api, '_collect_call', side_effect=rows+[TimeoutError()]):
                with self.assertRaises(TimeoutError) as err:
                    eshare_api.education_candidates('unused', NOW, ['www.eshare.go.kr'], None)
            self.assertEqual(operations.error_info(err.exception)['timeout_stage'], stage)

    def test_source_check_detects_missing_section_even_on_old_checked_report(self):
        data = briefing({'groceries':'checked'}, at=NOW, groceries=dict(produce=None, meat=dict(items=[{}])))
        errors, _, _ = source_check.evaluate([source('groceries')], data, NOW)
        self.assertIn('produce', ' '.join(errors))

    def test_shared_robots_is_one_timeout_with_three_affected_sources(self):
        keys = ['government', 'mss_press', 'mafra_press', 'other']
        defs = [dict(source(k), collect=dict(html_url='https://shared.example/' + k)) for k in keys]
        defs[-1]['collect']['html_url'] = 'https://other.example/'
        data = briefing(dict.fromkeys(keys, 'failed'), at=NOW)
        for key, stage in zip(keys, ['robots', 'robots_cached', 'robots_cached', 'robots']):
            data['source_health'][key]['timeout_stage'] = stage
        errors, warnings, _ = source_check.evaluate(defs, data, NOW)
        self.assertEqual(len(errors), 4)
        self.assertIn('timeout/robots_cached', errors[1])
        self.assertEqual(warnings, ['공유 robots 시간 초과 1건 · 영향 3곳 · government, mss_press, mafra_press'])

    def test_missing_cut_warns_without_marking_whole_section_failed(self):
        data = briefing({'groceries':'checked'}, at=NOW, groceries=dict(
            produce=dict(items=[{}]), meat=dict(items=[{}], missing=['one'])))
        errors, warnings, _ = source_check.evaluate([source('groceries')], data, NOW)
        self.assertEqual(errors, [])
        self.assertEqual(warnings, ['groceries: meat missing cuts=1'])
