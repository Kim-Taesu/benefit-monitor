import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from benefit_monitor import quality_report as qr
from benefit_monitor.subscriptions import sanitize

NOW = datetime.fromisoformat('2026-11-24T08:00:00+09:00')
GENERATED = '2026-11-24T03:47:59+09:00'
RAW = json.loads((Path(__file__).parent / 'fixtures/subscriptions/bundle-2026-11-18.json').read_text())


def sections(**over):
    data = dict(generated_at=GENERATED,
                groceries=dict(produce=dict(survey_date='2026-11-23', items=[{}]), meat=dict(survey_date='2026-11-23', items=[{}])),
                festivals=dict(fetched_at='2026-11-24T03:41:00+09:00', items=[]),
                health_notices=dict(fetched_at='2026-11-24T03:21:00+09:00', boards=[{}]),
                subscriptions=dict(fetched_at='2026-11-24T03:31:00+09:00', items=[{}]))
    data.update(over)
    return data


def messages(found):
    return [(f.level, f.message) for f in found]


class SectionTests(unittest.TestCase):
    def test_fresh_sections_pass(self):
        self.assertEqual(qr._sections(sections(), NOW), [])

    def test_monday_produce_survey_must_be_there_on_tuesday(self):
        # 2026-11-24 (Tue): the Monday table was dropped and Friday's 11-20 survey stayed up.
        data = sections(groceries=dict(produce=dict(survey_date='2026-11-20'), meat=dict(survey_date='2026-11-23')))
        self.assertEqual([f.level for f in qr._sections(data, NOW)], ['error'])
        # On Monday the newest survey is Friday's.
        monday = sections(generated_at='2026-11-23T03:46:00+09:00',
                          groceries=dict(produce=dict(survey_date='2026-11-20'), meat=dict(survey_date='2026-11-22')),
                          festivals=dict(fetched_at='2026-11-23T03:41:00+09:00'),
                          health_notices=dict(fetched_at='2026-11-23T03:21:00+09:00', boards=[{}]),
                          subscriptions=dict(fetched_at='2026-11-23T03:31:00+09:00', items=[{}]))
        self.assertEqual(qr._sections(monday, NOW), [])

    def test_missing_or_stale_sections_are_errors(self):
        data = sections(festivals=dict(fetched_at='2026-11-22T03:41:00+09:00'))
        data.pop('subscriptions')
        found = messages(qr._sections(data, NOW))
        self.assertIn(('error', 'festivals 수집이 공개 시각보다 48시간 오래됐습니다'), found)
        self.assertIn(('error', 'subscriptions 섹션이 공개본에 없습니다'), found)


class ItemTests(unittest.TestCase):
    def item(self, **over):
        return dict(dict(title='행사', summary='', valid_until='2026-11-30', deadline_at=None), **over)

    def test_summary_date_disagreeing_with_valid_until(self):
        # 2026-11-24 트레이더스: "29일까지" in the summary, valid_until the 26th.
        data = dict(items=[self.item(summary='오는 29일까지 특가 판매', valid_until='2026-11-26')])
        self.assertEqual([f.level for f in qr._items(data, NOW)], ['warn'])
        same = dict(items=[self.item(summary='11월 30일까지 열립니다')])
        self.assertEqual(qr._items(same, NOW), [])

    def test_expired_items_are_reported(self):
        data = dict(items=[self.item(valid_until='2026-11-23'), self.item(deadline_at='2026-11-24T07:00:00+09:00')])
        self.assertEqual([f.level for f in qr._items(data, NOW)], ['warn', 'warn'])


class PickTests(unittest.TestCase):
    def test_ai_pick_that_no_longer_passes_today_is_an_error(self):
        # Generated on 11-18 naming 특별공급 for 중화역 라온프라이빗 센트로, whose 특별공급 closed on 11-16.
        now = datetime.fromisoformat('2026-11-18T09:00:00+09:00')
        pick = dict(schema_version=1, generated_at='2026-11-18T08:00:00+09:00', day='2026-11-18', source='ai',
                    summary='중랑구 중화역 라온프라이빗 센트로는 신혼부부 특별공급과 1순위 접수가 있어요. 조건은 공고문에서 확인하세요.',
                    picks=[dict(id='2026000497', line='중랑구 1순위'), dict(id='2026940256', line='서초구 임의공급')])
        data = dict(subscriptions=sanitize(RAW, now), subscription_pick=pick)
        self.assertEqual([(f.level, f.section) for f in qr._picks(data, now)], [('error', 'subscription')])
        ok = dict(pick, summary='중랑구 중화역 라온프라이빗 센트로는 1순위와 2순위 접수가 있어요. 조건은 공고문에서 확인하세요.')
        self.assertEqual(qr._picks(dict(data, subscription_pick=ok), now), [])

    def test_rule_fallback_is_a_warning(self):
        data = dict(benefit_pick=dict(source='rule', picks=[{}]))
        self.assertEqual([(f.level, f.section) for f in qr._picks(data, NOW)], [('warn', 'benefit')])


class TopicTests(unittest.TestCase):
    def test_empty_topic_cards_are_an_error(self):
        found = qr._topics_and_festivals(dict(topic_cards=dict(topics=[], used_fallback=True)), NOW)
        self.assertEqual([f.level for f in found], ['error'])
        self.assertEqual(qr._topics_and_festivals(dict(topic_cards=dict(topics=[{}])), NOW), [])


class StageAndStateTests(unittest.TestCase):
    def test_only_final_warns_about_paid_but_invisible_results(self):
        usage = dict(days=[dict(day=f'2026-11-{day}', kinds={'benefit': dict(requests=1, usd=.01, shown=False)})
                           for day in range(18, 25)])
        for stage in ('collection', 'final'):
            found, facts = qr.report(sections(items=[], status='partial'), NOW, usage=usage, stage=stage)
            self.assertEqual(any('썼지만' in f.message for f in found), stage == 'final')
            self.assertTrue(any('AI benefit' in fact for fact in facts))

    def test_pick_history_uses_real_days_and_breaks_streak_on_missing_data(self):
        rows = [dict(day=f'2026-11-{day}', kinds={'subscription': dict(requests=1, usd=.01, shown=day != 24)})
                for day in range(18, 25)]
        def check():
            return qr._ai_value(sections(), dict(days=rows))
        found, facts = check()
        self.assertFalse(found)
        self.assertIn('6/7', str(facts))
        for row in rows[-3:]:
            row['kinds']['subscription']['shown'] = False
        self.assertIn('3일 연속', check()[0][0].message)
        del rows[-2]['kinds']['subscription']['shown']
        self.assertFalse(check()[0])
        rows.pop(-2)
        self.assertFalse(check()[0])

    def test_quality_workflows_do_not_cancel_each_other(self):
        workflow = (Path(__file__).resolve().parents[1] / '.github/workflows/quality-report.yml').read_text()
        self.assertIn('--check-missing-festivals', workflow)
        self.assertNotIn('group: quality-report', workflow)
        self.assertIn("steps.data.outputs.fresh == 'true'", workflow)

    def test_possible_duplicate_needs_matching_dates_and_shared_evidence(self):
        a = dict(title="먹거리와 마켓 '커튼 콜 가든'", summary='세종문화회관 뒤뜰에서 만나는 겨울마켓',
                 valid_from='2026-11-17', valid_until='2027-01-03', url='https://example.org/a')
        b = dict(a, title='세종문화회관 겨울마켓', summary="세종문화회관 뒤뜰 '커튼 콜 가든'", url='https://example.org/b')
        self.assertIn('중복 의심', qr._items(dict(items=[a,b]), NOW)[0].message)
        for other in (dict(b, valid_from='2026-11-18'), dict(b, summary='세종문화회관의 다른 공연'), a):
            self.assertFalse(qr._items(dict(items=[a, other]), NOW))

    def test_missing_festivals_excludes_ended_and_present_ids(self):
        before = dict(festivals=dict(items=[dict(id='a', name='종료', end='2026-11-23'),
                                            dict(id='b', name='누락', end='2026-11-24'),
                                            dict(id='c', name='유지', end='2026-11-25')]))
        data = sections(festivals=dict(items=[dict(id='c')]))
        warning, = qr._missing_festivals(data, before)
        self.assertIn('1건', warning.message)
        self.assertIn('누락', warning.message)

    def test_collection_stage_leaves_out_what_the_ai_run_fills(self):
        # 2026-11-25: right after collection the grocery pick was hidden and topic cards were empty until the AI run.
        data = dict(status='partial', generated_at=GENERATED, items=[{}], topic_cards=dict(topics=[]),
                    benefit_pick=dict(source='rule', picks=[{}]))
        before = dict(data, grocery_pick=dict(picks=[{}]))
        final, _ = qr.report(data, NOW, before)
        early, facts = qr.report(data, NOW, before, stage='collection')
        self.assertTrue(any(f.section == '주제' for f in final))
        self.assertTrue(any('grocery_pick' in f.message for f in final))
        self.assertFalse(any(qr._ai_dependent(f) for f in early))
        self.assertIn('수집 직후 단계', facts[-1])
        # Section problems are still errors right after collection.
        self.assertTrue(any(f.section == '축제' and f.level == 'error' for f in early))

    def test_encrypted_state_near_its_cap(self):
        cap = qr.STATE_CAP
        found, facts = qr._state({'ai-runtime.age': int(cap * 0.98), 'ai-corpus.age': 784579})
        self.assertEqual([(f.level, f.section) for f in found], [('error', '상태')])
        self.assertEqual(len(facts), 2)
        self.assertEqual([f.level for f in qr._state({'ai-corpus.age': int(cap * 0.92)})[0]], ['warn'])
        self.assertEqual(qr._state(None), ([], []))

    def test_runtime_is_an_error_a_day_before_the_preflight_blocks_the_run(self):
        # 2026-11-29: 7,856,503 bytes (94%) was only a warning, 8 KB under the 7.5 MiB preflight.
        from benefit_monitor.age_state import PREFLIGHT_PACKED
        self.assertEqual(qr.RUNTIME_PREFLIGHT, PREFLIGHT_PACKED)
        # Since 2026-11-29 the preflight is 15 MiB (cap 16 MiB); the same distances to it as on 11-28/11-29.
        limit, day = PREFLIGHT_PACKED, qr.RUNTIME_DAILY_GROWTH
        found, _ = qr._state({'ai-runtime.age': limit - 8 * 1024})
        self.assertEqual([f.level for f in found], ['error'])
        self.assertIn('사전 검사', found[0].message)
        self.assertIn('15 MiB', found[0].message)
        self.assertEqual([f.level for f in qr._state({'ai-runtime.age': limit - day + 1})[0]], ['error'])  # < a day of room
        self.assertNotIn('error', [f.level for f in qr._state({'ai-runtime.age': limit - day - 1})[0]])  # a day fits
        self.assertEqual([f.level for f in qr._state({'ai-runtime.age': 7_856_503})[0]], [])  # 11-29 size: fine now


class CommandTests(unittest.TestCase):
    def test_exit_code_and_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'briefing.json'
            path.write_text(json.dumps(dict(status='collection_failed', generated_at=GENERATED, items=[])))
            self.assertEqual(qr.main(['--briefing', str(path), '--now', NOW.isoformat()]), 1)
            self.assertEqual(qr.main(['--briefing', str(Path(tmp) / 'missing.json')]), 1)

    def test_markdown_lists_errors_first(self):
        text = qr.markdown([qr.Finding('warn', 'a', 'w'), qr.Finding('error', 'b', 'e')], ['fact'])
        self.assertIn('결과: **실패** · 오류 1 · 경고 1', text)
        self.assertLess(text.index('| ❌ 오류 | b | e |'), text.index('| ⚠️ 경고 | a | w |'))


class SourceFactsTests(unittest.TestCase):
    def test_counts_urls_and_age_without_candidate_details(self):
        data = dict(items=[dict(source='a', url='same')]*2,
                    source_health={'a': {'consecutive_failures': 120}, 'b': {'consecutive_failures': 4}},
                    review_queue=[dict(source='a', first_seen_at='2026-11-21T16:00:00Z', id='private'),
                                  dict(source='a', first_seen_at='invalid')])
        facts = qr.source_facts(data, NOW)
        self.assertIn('공개 URL 1건 · 검토 큐 2건 · 최초 관측 후 최장 2일 · 연속 실패 120회', facts[0])
        self.assertIn('b · 공개 URL 0건', facts[1])
        self.assertNotIn('private', str(facts))

class PriceCoverageTests(unittest.TestCase):
    def test_rights_are_separate_from_sales_and_unknown_prices(self):
        now = datetime.fromisoformat(RAW['fetched_at'])
        data = sanitize(RAW, now)
        data['items'] = data['items'][:2]
        for row, kind in zip(data['items'][1]['types'], ('분양권', '매매', '입주권')):
            row['trade'] = dict(kind=kind, month='2026-11', amount=100000)
        facts = qr.subscription_facts({'subscriptions': data}, now)
        self.assertIn('매매 1개 / 분양권 1개 / 입주권 1개', facts[1])
        self.assertIn(data['items'][0]['id'], facts[2])
        data['items'][1]['trade_status'] = 'unavailable'
        facts = qr.subscription_facts({'subscriptions': data}, now)
        self.assertIn('조회 미확인 1곳', facts[0])
        self.assertIn('매매 0개', facts[1])

    def test_stale_is_not_an_empty_result(self):
        self.assertIn('보류', qr.subscription_facts({'subscriptions': RAW}, NOW)[0])
        current = dict(RAW, items=[], fetched_at=NOW.isoformat())
        self.assertIn('청약 0곳', qr.subscription_facts({'subscriptions': current}, NOW)[0])


if __name__ == '__main__':
    unittest.main()

class CollectionQualityTests(unittest.TestCase):
    def test_christmas_and_weekend(self):
        self.assertEqual(qr._previous_weekday(qr.date(2026, 12, 28)), qr.date(2026, 12, 24))
        self.assertEqual(qr._previous_weekday(qr.date(2026, 12, 29)), qr.date(2026, 12, 28))

    def test_idle_source(self):
        facts = qr.source_facts(dict(source_health={'idle': dict(last_success_at='2026-12-25T18:46:00Z')}), NOW)
        self.assertIn('마지막 성공 2026-12-26T03:46+09:00', facts[0])
