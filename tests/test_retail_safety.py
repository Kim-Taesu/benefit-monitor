from datetime import datetime, timedelta
import unittest

from benefit_monitor import auto_release, operations, quality_report

NOW = datetime.fromisoformat('2026-12-31T03:48:54+09:00')


def offer(**changes):
    record = dict(source='retail', title='새해 할인', summary='12월 31일~1월 3일 할인 행사',
                  conditions='한우 등심 50% 할인 6,940원·7,940원, 사과 3kg 9,980원. 행사카드 결제 또는 신세계포인트 적립',
                  valid_from='2026-12-31', valid_until='2027-01-02', review={'kind':'ai_auto'})
    return record | changes


class RetailSafety(unittest.TestCase):
    def test_conflict_detected_in_public_report_and_existing_auto_records(self):
        items = {'a':offer(), 'b':offer(review={'kind':'human'})}
        findings = quality_report._items({'items':[items['a']]}, NOW)
        self.assertTrue(any('기간' in f.message for f in findings))
        self.assertEqual(auto_release.rule_withdrawals(items, NOW), {'a':'retail_period'})
        self.assertEqual(items['a']['status'], 'withdrawn')
        self.assertNotIn('status', items['b'])

    def test_price_unit_and_payment_are_local_to_each_offer(self):
        from benefit_monitor.retail import hold_reason
        good = offer(valid_until='2027-01-03', conditions='1월 1일~2일 한우 등심 100g 행사카드 결제 시 6,940원·7,940원, 사과 3kg 9,980원')
        self.assertIsNone(hold_reason(good))
        self.assertEqual(hold_reason(offer(valid_until='2027-01-03')), 'retail_unit')
        self.assertEqual(hold_reason(good | {'conditions':'한우 100g 6,940원, 사과 3kg 9,980원. 행사카드 결제 또는 신세계포인트 적립'}), 'retail_payment')
        self.assertIsNone(hold_reason(good | {'conditions':'10만원 이상 결제 시 5,000원 할인 쿠폰'}))
        self.assertIsNone(hold_reason(offer(source='seoul')))

    def test_shorter_product_period_and_specific_card_in_cited_body(self):
        from benefit_monitor.retail import hold_reason
        body = ['1월 1일(금)부터 2일(토)까지 한우 등심(100g)을 행사카드 결제 시 6,940원에 판매한다.']
        item = offer(valid_until='2027-01-03', conditions='한우 등심 100g 6,940원')
        self.assertEqual(hold_reason(item, body), 'retail_period')
        item['conditions'] = '1월 1일~2일 한우 등심 100g 6,940원'
        self.assertEqual(hold_reason(item, body), 'retail_payment')
        item['conditions'] += ' 행사카드 결제 시'
        self.assertIsNone(hold_reason(item, body))
        item['conditions'] = item['conditions'].replace('100g', '1kg')
        self.assertEqual(hold_reason(item, body), 'retail_unit')

    def test_dates(self):
        from benefit_monitor.retail import hold_reason
        for summary in ('12월 31일(목)부터 1월 3일(일)까지', '2026.12.31~2027.1.3', '1월 3일까지', '1월 1일~2일'):
            self.assertEqual(hold_reason(offer(summary=summary, conditions='행사카드 결제')), 'retail_period', summary)
        self.assertIsNone(hold_reason(offer(summary='12월 31일부터 1월 2일까지', conditions='행사카드 결제')))


class CollectionDiagnostics(unittest.TestCase):
    def test_failure_retains_old_candidate_until_success(self):
        record = dict(source='government', pending_reason='manual_review', last_seen_at=(NOW-timedelta(days=3)).isoformat())
        state = {'items':{'old':record, 'recent':record | {'last_seen_at':NOW.isoformat()},
                          'dated':record | {'pending_deadline':'2027-01-02'}}}
        report = {'needs_recheck':[]}
        rows = operations.queue(report, state, NOW, successful=[])
        self.assertEqual(len(rows), 3)
        data = dict(generated_at=NOW.isoformat(), review_queue=rows,
                    source_health={'government':dict(consecutive_failures=1,error_category='timeout',last_attempt_at=NOW.isoformat())})
        self.assertIn('검토 대상 2건 · 장애 보존 1건', ' '.join(quality_report.source_facts(data, NOW+timedelta(days=4))))
        recovered = operations.queue(report, state, NOW, successful=['government'])
        self.assertEqual({r['id'] for r in recovered}, {'recent','dated'})

    def test_timeout_phases_survive_sanitization_without_retrying_shared_robots(self):
        from unittest.mock import patch
        from urllib.error import URLError
        from benefit_monitor.collectors import html
        from benefit_monitor import live_check
        cache, failures = {}, []
        source = dict(html_url='https://www.korea.kr/news', domains=['www.korea.kr'],
                      article_path_pattern='news', keywords=[])
        with patch.object(html, 'fetch', side_effect=[URLError(TimeoutError()), b'', TimeoutError()]) as fetch:
            for key in ('government', 'mss_press', 'listing'):
                with self.assertRaises((TimeoutError, URLError)) as caught:
                    html.collect(source | {'id':key}, cache if key != 'listing' else {})
                failures.append(dict(source=key, **operations.error_info(caught.exception)))
            self.assertEqual(fetch.call_count, 3)
        state = operations.sanitize({}, [], NOW)
        operations.health(state, [], failures, NOW)
        ids = [r['source'] for r in failures]
        clean = operations.sanitize(state, ids, NOW)
        health = clean['sources']
        self.assertEqual([health[k]['timeout_stage'] for k in ids], ['robots','robots_cached','listing'])
        data = dict(source_health=health, coverage={'sources':[dict(source=k,status='failed') for k in ids]})
        warnings = live_check.check(data, now=NOW).warnings
        self.assertTrue(any('시간 초과 영향 3곳' in w and '공유 robots 실패 재사용' in w for w in warnings))
        operations.health(clean, ids, [], NOW)
        self.assertFalse(any('timeout_stage' in h for h in health.values()))
        self.assertFalse(any('시간 초과 영향' in w for w in live_check.check(data, now=NOW).warnings))
