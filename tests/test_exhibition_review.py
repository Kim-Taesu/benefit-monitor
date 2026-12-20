"""전시 후보 순서와 실행 요약. 공식 HTTP와 모델 호출 없이 검증한다."""
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from benefit_monitor import ai_review, ai_verify, cost_policy, exhibition_review
from benefit_monitor.discovery_search import SUMMARY
from benefit_monitor.models import Benefit
from benefit_monitor.store import save, load

NOW = datetime.fromisoformat('2026-12-20T10:51:00+09:00')


def candidate(source, number, summary='일반 안내'):
    return Benefit(source, f'https://www.example.org/{number}', '공개 금지 제목', summary)


class ExhibitionReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.sources = {key: {'domains': ['www.example.org'], 'id': key}
                        for key in ('seoul', 'museum', 'mmca')}
        save(self.root/'sources.yaml', {'sources': list(self.sources.values())})
        self.plain = candidate('seoul', 1)
        self.art = candidate('mmca', 2)
        self.museum = candidate('museum', 3)
        cost_policy.reset(100)
        self.addCleanup(cost_policy.reset)

    def test_new_exhibitions_follow_withdrawn_ready_and_discovery_and_rotate(self):
        withdrawn, ready = candidate('seoul', 4), candidate('seoul', 5)
        lead = candidate('seoul', 6, SUMMARY)
        save(self.root/'cache/ai_publish/approved.json', {withdrawn.id: {'recheck_priority': True}})
        save(self.root/'cache/ai_review/state.json', {'items': {
            ready.id: {'model_status': 'validated_draft', 'run_id': 'draft'},
            self.museum.id: {'last_checked_at': (NOW - timedelta(days=1)).isoformat()}}})
        candidates = [self.plain, self.art, self.museum, lead, ready, withdrawn]
        with patch.object(ai_review, 'auto_decide', return_value={'publish': True}), \
                patch.object(ai_review.OfficialReader, 'read', side_effect=TimeoutError) as read:
            result = ai_review.review_candidates(self.root, [i.data() for i in candidates], NOW, 1)
        self.assertEqual([call.args[0]['url'] for call in read.call_args_list],
                         [i.url for i in (withdrawn, ready, lead, self.art, self.plain, self.museum)])
        self.assertEqual(result['exhibition_order'], {self.art.id: 4, self.museum.id: 6})

    def test_triage_preserves_audit_and_checks_exhibition_first(self):
        approved = candidate('seoul', 9)
        with patch.object(ai_verify.OfficialReader, 'read', side_effect=TimeoutError) as read:
            result = ai_verify.run(self.root, [approved], [self.plain.data(), self.art.data(), self.museum.data()],
                          {}, self.sources, NOW, max_items=2)
        self.assertEqual([call.args[0]['url'] for call in read.call_args_list],
                         [approved.url, self.art.url])
        self.assertEqual(result['exhibition_wait'], {self.museum.id: 'verify_limit'})

    def test_http_limit_does_not_mark_unseen_items_checked(self):
        cost_policy.reset(1)
        cost_policy.budget.consume()
        result = ai_review.review_candidates(self.root, [self.art.data()], NOW, 1)
        self.assertEqual(result['stopped'], 'http_limit')
        self.assertEqual(exhibition_review.research_status(self.art.id, result, {}, {}, {}), 'http_limit')
        self.assertEqual(load(self.root/'cache/ai_review/state.json', None)['items'], {})

    def test_private_summary_separates_stale_decision_failure_and_limit(self):
        rows = [self.art, self.museum, candidate('mmca', 4), candidate('museum', 5), candidate('mmca', 6)]
        records = {i.id: dict(source=i.source, last_seen_at=NOW.isoformat()) for i in rows}
        save(self.root/'delivery/public/briefing.json', {'items': [self.art.data()],
             'operational_state': {'items': records}})
        save(self.root/'cache/ai_verify/state.json', {'items': {
            self.art.id: {'last_checked_at': NOW.isoformat(), 'decision': {'reason': 'ongoing'}}}})
        save(self.root/'cache/ai_review/state.json', {'items': {
            self.art.id: {'model_status': 'validated_draft', 'auto_publish': {'publish': True}},
            self.museum.id: {'auto_publish': {'publish': False, 'reasons': ['cost_missing', '민감한 원문']}},
            rows[2].id: {'auto_publish': {'publish': True}},
            rows[3].id: {'investigation_status': 'insufficient_evidence',
                         'missing_fields': ['event_period', 'cost_details', '민감한 원문']}}})
        review = dict(exhibition_order={r.id: n for n, r in enumerate(rows, 1)}, stopped='research_limit',
                      failures=[dict(candidate_id=rows[2].id, code='official_fetch_failed')],
                      rows=[dict(candidate_id=self.art.id, status='unchanged'),
                            dict(candidate_id=self.museum.id, status='validated_draft'),
                            dict(candidate_id=rows[3].id, status='validated_draft')])
        path = self.root/'summary.md'
        with patch.dict(os.environ, GITHUB_STEP_SUMMARY=str(path)):
            exhibition_review.append_summary(self.root, {'ai_review': review}, NOW)
        text = path.read_text()
        self.assertIn('ongoing | 1 | 기존 결과 재사용 · validated_draft · 공개 기준 통과 | 포함', text)
        self.assertIn('cost_missing', text)
        self.assertIn('3 | official_fetch_failed | 미포함', text)
        self.assertIn('insufficient_evidence · 미확인(기간, 비용 조건)', text)
        self.assertIn('5 | research_limit | 미포함', text)
        for value in ('민감한 원문', '공개 금지 제목', 'https://'):
            self.assertNotIn(value, text)

    def test_summary_distinguishes_missing_listing_and_dismissed(self):
        save(self.root/'delivery/public/briefing.json', {'operational_state': {'items': {
            self.art.id: {'source': 'mmca', 'last_seen_at': (NOW-timedelta(hours=1)).isoformat()},
            self.museum.id: {'source': 'museum', 'last_seen_at': NOW.isoformat(),
                             'ai_dismissed': {'reason': 'ended'}}}}})
        report = {'review_queue': [{'id': self.art.id}], 'collection': {'successful_sources': ['museum']}}
        text = exhibition_review.summary(self.root, report, NOW)
        self.assertIn('목록 수집 미확인', text)
        self.assertIn('제외 · ended', text)

    def test_probe_matches_report_id_without_publishing_title(self):
        from benefit_monitor.source_registry import probe
        with patch('benefit_monitor.collectors.public.collect', return_value=[self.art.data()]):
            result = probe(Path(__file__).resolve().parents[1], 'mmca')
        self.assertEqual(result['items'][0]['candidate_id'], self.art.id)

    def test_one_research_slot_is_used_by_new_exhibition_and_result_is_private(self):
        from benefit_monitor.cli import run
        from benefit_monitor.publish import run as publish
        snapshot = dict(incoming=[i.data() for i in (self.plain, self.art, self.museum)],
                        district_coverage=[], successful_sources=list(self.sources), failures=[], handoffs=[])
        doc = dict(id='doc-1', body_hash='a'*64, body='합성 문서', links=[])
        with patch.object(ai_review.OfficialReader, 'read', return_value=doc), \
                patch.object(ai_review, 'invoke', return_value={'status': 'rejected_draft', 'run_id': 'test'}) as model:
            report = run(self.root, online=True, ai_review=True, ai_execute=True, now=NOW,
                         snapshot=snapshot, ai_max_candidates=1)
        self.assertEqual(model.call_count, 1)
        self.assertEqual(report['ai_review']['rows'][0]['candidate_id'], self.art.id)
        publish(self.root, now=NOW)
        text = exhibition_review.summary(self.root, report, NOW)
        self.assertIn('1 | rejected_draft | 미포함', text)
        self.assertIn('2 | research_limit | 미포함', text)
        public = (self.root/'delivery/public/briefing.json').read_text()
        self.assertNotIn('exhibition_order', public)
        self.assertNotIn('rejected_draft', public)

    def test_investigation_status_is_not_duplicated(self):
        status = 'awaiting_api_authorization'
        text = exhibition_review.research_status(self.art.id, {}, {self.art.id: status}, {},
                                                  {self.art.id: {'investigation_status': status}})
        self.assertEqual(text, status)
