import io
import json
import socket
import ssl
import tempfile
import unittest
from contextlib import nullcontext, redirect_stderr
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError

from benefit_monitor import cli, collection_network as net, cost_policy, eshare_api
from benefit_monitor.collectors import rss
from benefit_monitor.store import load, save
from test_groceries import NOW
from test_mss_press import mss_source


def listing(key, host):
    return dict(mss_source(), id=key, name=key, network=dict(diagnostics=True, deferred_retry=True), routes=[], domains=[host],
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
            save(root/'sources.yaml', dict(sources=sources, collection_network={'retry_delay_seconds':5}, max_age_days=7, max_http_requests=budget))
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
        with patch('urllib.request.build_opener') as opener, net.collecting(net.Source('government', diagnostics=True)):
            opener.return_value.open.side_effect = HTTPError('https://www.korea.kr/robots.txt',403,'',{},None)
            with self.assertRaises(HTTPError):
                rss.fetch('https://www.korea.kr/robots.txt',['www.korea.kr'])
            self.assertEqual(opener.return_value.open.call_count, 1)

    def test_api_retry_shares_budget_and_keeps_key_out_of_logs(self):
        request = net.Source('eshare', diagnostics=True, retry_delay=5)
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

    def test_diagnostics_without_deferred_retry(self):
        request = net.Source.from_config({'id': 'extra', 'network': {'diagnostics': True}}, {})
        log = io.StringIO()
        with net.collecting(request), redirect_stderr(log), net.attempt('robots', 1, cost_policy.RequestBudget()):
            self.assertTrue(net.handlers())
            self.assertTrue(net.retry_now('robots'))
        self.assertIn('collection_http', log.getvalue())

    def test_deferred_retry_without_transport_logging(self):
        request = net.Source.from_config({'id': 'extra', 'network': {'deferred_retry': True}},
                                         {'retry_delay_seconds': 9})
        log = io.StringIO()
        with patch.object(net, 'monotonic', return_value=10), patch.object(net, 'sleep') as sleep, redirect_stderr(log):
            with net.collecting(request), self.assertRaises(net.Deferred):
                self.assertFalse(net.handlers())
                budget = net.api_budget(eshare_api.Budget, 10)
                with net.attempt('listing', 1, budget):
                    net.retry_now('api_first')
            with net.collecting(request):
                self.assertIs(net.api_budget(eshare_api.Budget, 10), budget)
                with net.attempt('listing', 1, budget):
                    self.assertFalse(net.retry_now('api_first'))
            sleep.assert_called_once_with(9)
        self.assertNotIn('collection_http', log.getvalue())

    def test_runner_header_rejects_user_text(self):
        header = '2027-01-02T00:00:00Z Region: us-west-2\n2027-01-02T00:00:00Z Cloud: AWS\n'
        self.assertIn('AWS · us-west-2',net.runner_summary(header))
        self.assertNotIn('AWS',net.runner_summary('##[endgroup]\n'+header))
        self.assertNotIn('sensitive',net.runner_summary('timestampZ Region: sensitive/?key'))


class TimingTests(unittest.TestCase):
    def transport(self, failure=None, proxy=False):
        log = io.StringIO()
        ctx, first, second = MagicMock(), MagicMock(), MagicMock()
        first.connect.side_effect = TimeoutError('sensitive')
        addresses = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.1', n)) for n in (1, 2)]
        error = {'dns': socket.gaierror, 'certificate': ssl.SSLCertVerificationError}.get(failure, TimeoutError)
        with patch('socket.getaddrinfo', return_value=addresses) as resolve, \
                patch('socket.socket', side_effect=[first, second]), \
                patch('http.client.HTTPConnection._tunnel') as tunnel, \
                redirect_stderr(log), net.collecting(net.Source('government', diagnostics=True)):
            handshake = ctx.wrap_socket.return_value.do_handshake
            if failure:
                phases = {'dns': resolve, 'tcp': second.connect, 'proxy_tunnel': tunnel,
                          'tls': handshake, 'certificate': handshake}
                phases[failure].side_effect = error('sensitive')
            connection = net._Connection('proxy' if proxy else 'www.korea.kr', timeout=15, context=ctx)
            if proxy:
                connection.set_tunnel('www.korea.kr')
            expected = self.assertRaises(error) if failure else nullcontext()
            with expected, net.attempt('robots', 1, cost_policy.RequestBudget()):
                connection.connect()
            if not failure:
                self.assertEqual(ctx.wrap_socket.call_args.kwargs['server_hostname'], 'www.korea.kr')
                handshake.assert_called_once()
            resolve.assert_called_once()
            if failure != 'dns':
                first.close.assert_called_once()
                second.settimeout.assert_called_once_with(15)
            if failure == 'tcp':
                second.close.assert_called_once()
            if failure in ('tls', 'certificate'):
                ctx.wrap_socket.return_value.close.assert_called_once()
        self.assertNotIn('sensitive', log.getvalue())
        self.assertNotIn('127.0.0.1', log.getvalue())
        return json.loads(log.getvalue().split('collection_http ')[1])

    def test_transport_failure_phases(self):
        for phase in ('dns', 'tcp', 'proxy_tunnel', 'tls'):
            with self.subTest(phase=phase):
                event = self.transport(phase, proxy=phase == 'proxy_tunnel')
                self.assertEqual(event['phase'], phase)
                for field in ('dns_ms', 'dns_tcp_ms', 'connect_tls_ms'):
                    self.assertIn(field, event)
                self.assertEqual('tcp_ms' in event, phase != 'dns')
                self.assertEqual('tls_ms' in event, phase == 'tls')
                self.assertEqual('tls_setup_ms' in event, phase == 'tls')

    def test_address_fallback_and_tunnel(self):
        for proxy in (False, True):
            event = self.transport(proxy=proxy)
            self.assertEqual(event['phase'], 'send')
            self.assertEqual(event['tcp_attempts'], 2)
            self.assertEqual('proxy_tunnel_ms' in event, proxy)
            self.assertEqual(event['target'], 'proxy' if proxy else 'origin')
            self.assertIn('tls_ms', event)

    def test_certificate_rejection_is_tls(self):
        event = self.transport('certificate')
        self.assertEqual((event['phase'], event['result']), ('tls', 'tls'))

    def test_redirect_dns_failure_omits_previous_connection_timings(self):
        log = io.StringIO()
        addresses = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.1', 443))]
        with patch('socket.getaddrinfo', side_effect=[addresses, socket.gaierror()]), patch('socket.socket'), \
                redirect_stderr(log), net.collecting(net.Source('government', diagnostics=True)), self.assertRaises(socket.gaierror), \
                net.attempt('listing', 1, cost_policy.RequestBudget()):
            for host in ('first', 'redirect'):
                net._Connection(host, context=MagicMock()).connect()
        event = json.loads(log.getvalue().split('collection_http ')[1])
        self.assertEqual(event['phase'], 'dns')
        self.assertFalse({'tcp_ms', 'tls_ms', 'tls_setup_ms', 'tcp_attempts'} & event.keys())
        self.assertEqual(event['connections'], 2)

    def test_response_failures(self):
        for phase in ('headers', 'body'):
            log = io.StringIO()
            with redirect_stderr(log), net.collecting(net.Source('eshare', diagnostics=True, retry_delay=5)), \
                    self.assertRaises(TimeoutError), net.attempt('api_first', 1, cost_policy.RequestBudget()):
                if phase == 'headers':
                    with patch('http.client.HTTPConnection.getresponse', side_effect=TimeoutError()):
                        net._Connection('localhost').getresponse()
                else:
                    reader = MagicMock()
                    reader.read.side_effect = TimeoutError()
                    net.read(reader, 10)
            event = json.loads(log.getvalue().split('collection_http ')[1])
            self.assertEqual(event['phase'], phase)
            self.assertIn(phase + '_ms', event)
