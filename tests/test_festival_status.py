import unittest
from unittest.mock import patch

from benefit_monitor import festivals, quality_report as qr
from benefit_monitor import festival_status as status

ID = '79dfeea3-fbe9-4033-b9c5-2b2a8178db83'
ROW = dict(id=ID, name='간절곶 해맞이', end='2027-01-01', url=festivals.DETAIL + ID)
PAGE = f'''<html><head><link rel="canonical" href="https://korean.visitkorea.or.kr:443/kfes/detail/fstvlDetail.do?fstvlCntntsId={ID}"></head>
<section class="poster_title"><div class="festival_info"><div class="status_wrap">
<div class="timer-area cancel"><p class="time_num">축제 취소</p></div></div>
<h2 id="festival_head">간절곶 해맞이</h2></div></section>
<span class="badge ongoing">개최중</span></html>'''


def snapshot(hour, *items):
    return dict(generated_at=f'2026-12-31T{hour}:00:00+09:00', festivals=dict(items=list(items)))


class FestivalStatusTests(unittest.TestCase):
    def test_only_current_event_status_counts(self):
        self.assertTrue(status.cancelled(PAGE, ROW))
        for body in (PAGE.replace(ID, 'other'), PAGE.replace('간절곶', '다른 행사'),
                     PAGE.replace('축제 취소', '축제 취소 아님'), PAGE.replace('timer-area cancel','timer-area'),
                     PAGE.replace('poster_title','recommend_festival_content'),
                     PAGE.replace('축제 취소', '개최중') + '<!-- 축제 취소 -->'):
            self.assertFalse(status.cancelled(body, ROW))

    @patch.object(status, '_read', side_effect=['User-agent: *\nAllow: /', PAGE, TimeoutError()])
    def test_mixed_report_skips_ended_present_and_duplicates(self, read):
        other = dict(ROW, id='1'+ID[1:], name='원인 불명', url=festivals.DETAIL+'1'+ID[1:])
        ended = dict(ROW, id='2'+ID[1:], end='2026-12-30')
        current = dict(ROW, id='3'+ID[1:])
        before = snapshot('03', ROW, other, ended, current)
        facts = []
        warnings = qr._missing_festivals(snapshot('13', current), before, same_day=[ROW], cancellation_facts=facts)
        self.assertEqual(read.call_count, 3)
        self.assertIn('취소 확인', facts[0])
        self.assertIn(ROW['name'], facts[0])
        self.assertEqual(len(warnings), 1)
        self.assertIn('원인 미확인', warnings[0].message)
        self.assertIn(other['name'], warnings[0].message)
        self.assertNotIn(ROW['name'], warnings[0].message)

    @patch.object(status, '_read')
    def test_offline_invalid_url_robots_and_budget(self, read):
        after, before = snapshot('13'), snapshot('03', ROW)
        self.assertTrue(qr._missing_festivals(after, before))
        self.assertFalse(status.confirm([dict(ROW, url='https://other.invalid/'), dict(ROW, id='bad')]))
        self.assertFalse(qr._missing_festivals(before, before, cancellation_facts=[]))
        read.assert_not_called()
        read.return_value='User-agent: *\nDisallow: /kfes/'
        self.assertFalse(status.confirm([ROW]))
        self.assertEqual(read.call_count, 1)
        read.reset_mock()
        read.side_effect=['User-agent: *\nAllow: /']+[PAGE]*4
        ids=[str(n)+ID[1:] for n in range(8)]
        status.confirm([dict(ROW, id=i,url=festivals.DETAIL+i) for i in ids])
        self.assertEqual(read.call_count, 5)

    @patch.object(qr.subprocess, 'run')
    @patch.object(qr, '_git_json')
    def test_same_day_removal_keeps_daily_baseline(self, load, run):
        yesterday = dict(snapshot('23'), generated_at='2026-12-30T23:00:00+09:00')
        run.return_value.stdout='new\nmorning\nyesterday'
        load.side_effect=[snapshot('13'), snapshot('03', ROW), yesterday]
        current, previous, earlier = qr.from_git('FETCH_HEAD')
        self.assertEqual(previous, yesterday)
        warnings = qr._missing_festivals(current, previous, same_day=earlier)
        self.assertIn(ROW['name'], warnings[0].message)

    @patch.object(status, 'build_opener')
    def test_budget_denies_before_request_and_redirects_are_disabled(self, build):
        with patch.object(status.cost_policy, 'budget', status.cost_policy.RequestBudget(1)) as budget:
            response = build.return_value.open.return_value.__enter__.return_value
            response.status = 200
            response.url = status.ROBOTS
            response.read.return_value = b'User-agent: *\nAllow: /'
            self.assertFalse(status.confirm([ROW]))
            self.assertEqual(budget.used, 1)
            self.assertIsInstance(build.call_args.args[0], status.NoRedirect)
            build.return_value.open.assert_called_once()

    @patch.object(status, '_read', side_effect=['User-agent: *\nAllow: /', PAGE])
    def test_confirmed_cancellation_is_a_fact_without_warning(self, read):
        facts = []
        self.assertEqual(qr._missing_festivals(snapshot('13'), snapshot('03', ROW), cancellation_facts=facts), [])
        self.assertIn(ROW['url'], facts[0])
        self.assertEqual(read.call_count, 2)
