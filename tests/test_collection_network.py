import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from benefit_monitor import cli, collection_network as net, cost_policy, eshare_api
from benefit_monitor.collectors import rss
from benefit_monitor.store import load, save
from test_groceries import NOW
from test_mss_press import mss_source


def listing(key, host):
    return dict(mss_source(), id=key, name=key, routes=[], domains=[host],
                html_url='https://'+host+'/list', keywords=['할인'], allow_empty=True)


class NetworkTests(unittest.TestCase):
    def run_collection(self, responses, budget=20):
        sources = [listing('government','www.korea.kr'), listing('mss_press','www.korea.kr'),
                   listing('mof_press','www.mof.go.kr')]
        calls = []
        def open_request(request, timeout):
            calls.append(request.full_url)
            result = responses.pop(0)
            if isinstance(result, Exception):
                raise result
            return io.BytesIO(result)
        log = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, patch('urllib.request.build_opener') as opener, \
                patch.object(net,'sleep'), redirect_stderr(log):
            opener.return_value.open.side_effect = open_request
            root = Path(tmp)
            save(root/'sources.yaml', dict(sources=sources, max_age_days=7, max_http_requests=budget))
            report = cli.run(root, online=True, now=NOW)
            failures = load(root/'cache/collection_log.json', [])
        self.assertEqual(cost_policy.budget.used, len(calls))
        self.assertNotIn('sensitive', log.getvalue())
        events = [json.loads(line.split(' ',1)[1]) for line in log.getvalue().splitlines()
                  if line.startswith('collection_http ')]
        return calls, failures, events, report['collection']['successful_sources']

    def test_resume_after_unrelated_success_with_shared_robots(self):
        page = b'<a href="/briefing/pressReleaseView.do?newsId=1">other</a>'
        calls, failures, events, ok = self.run_collection([URLError(TimeoutError('sensitive')), b'',page,b'',page,page])
        self.assertEqual(calls, ['https://www.korea.kr/robots.txt','https://www.mof.go.kr/robots.txt',
                                'https://www.mof.go.kr/list','https://www.korea.kr/robots.txt',
                                'https://www.korea.kr/list','https://www.korea.kr/list'])
        self.assertEqual(failures, [])
        self.assertEqual(ok, ['mof_press','government','mss_press'])
        self.assertEqual([e['attempt'] for e in events], [1,1,1,2,1,1])
        self.assertEqual(events[0]['result'], 'timeout')
        self.assertIn('body_ms', events[-1])

    def test_second_timeout_is_final_and_shared(self):
        calls, failures, events, ok = self.run_collection([TimeoutError(),TimeoutError(),TimeoutError(),TimeoutError()])
        self.assertEqual(len(calls), 4)
        self.assertEqual([f['timeout_stage'] for f in failures], ['robots','robots_cached','robots'])
        self.assertFalse(ok)

    def test_budget_exhaustion_stops_recovery(self):
        calls, failures, events, ok = self.run_collection([TimeoutError(),TimeoutError()], budget=2)
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(failures), 3)
        self.assertTrue(all(f['category']=='request_budget' for f in failures))

    def test_denial_never_retried(self):
        cost_policy.reset(5)
        with patch('urllib.request.build_opener') as opener, net.collecting(net.Source('government')):
            opener.return_value.open.side_effect = HTTPError('https://www.korea.kr/robots.txt',403,'',{},None)
            with self.assertRaises(HTTPError):
                rss.fetch('https://www.korea.kr/robots.txt',['www.korea.kr'])
            self.assertEqual(opener.return_value.open.call_count, 1)

    def test_api_retry_shares_budget_and_keeps_key_out_of_logs(self):
        request = net.Source('eshare')
        log = io.StringIO()
        with patch.object(eshare_api,'network_open',side_effect=[TimeoutError(), TimeoutError()]), \
                patch.object(net,'sleep'), redirect_stderr(log):
            for expected in (net.Deferred,TimeoutError):
                with net.collecting(request), self.assertRaises(expected):
                    budget = net.api_budget(eshare_api.Budget, 10)
                    eshare_api._collect_call(eshare_api.EDU_LIST, {}, 'sensitive', budget)
        self.assertEqual(budget.used, 2)
        self.assertNotIn('sensitive',log.getvalue())
        self.assertNotIn('https://',log.getvalue())

    def test_runner_header_rejects_user_text(self):
        header = '2027-01-02T00:00:00Z Region: us-west-2\n2027-01-02T00:00:00Z Cloud: AWS\n'
        self.assertIn('AWS · us-west-2',net.runner_summary(header))
        self.assertNotIn('AWS',net.runner_summary('##[endgroup]\n'+header))
        self.assertNotIn('sensitive',net.runner_summary('timestampZ Region: sensitive/?key'))
