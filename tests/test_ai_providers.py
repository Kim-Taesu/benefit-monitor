"""Provider boundaries with real budget files and simulated HTTPS responses."""
from datetime import datetime
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from benefit_monitor import cloud_daily, evaluation, variant_trial, web_search, wire_format
from benefit_monitor.ai_providers import HAIKU, LUNA, provider_for
from benefit_monitor.claude_trial import AIClient, TrialError, answer_text, configured_key, contract_fingerprint
from benefit_monitor.trial_budget import TrialBudget

ROOT = Path(__file__).resolve().parents[1]
NETWORK = 'benefit_monitor.claude_trial.network_open'
KEY = 'test-only-placeholder-key'


def reply(data):
    return io.BytesIO(json.dumps(data).encode())


def response(**changes):
    data = dict(model=LUNA + '-2026-10-01', status='completed', service_tier='default',
                usage=dict(input_tokens=1000, output_tokens=10,
                           input_tokens_details=dict(cached_tokens=400, cache_write_tokens=200)),
                output=[dict(type='message', role='assistant', content=[
                    dict(type='output_text', text='{"ok":true}')])])
    return dict(data, **changes)


class ProviderTests(unittest.TestCase):
    def setUp(self):
        directory = ROOT / '.tools' / 'verification-tmp'
        directory.mkdir(parents=True,exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=directory)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.budget = TrialBudget.initialize(self.root/'budget.json', HAIKU, '0.10', '0.50')
        env = patch.dict(os.environ, BENEFIT_AI_MODEL=LUNA)
        env.start()
        self.addCleanup(env.stop)
        self.client = AIClient(self.root, self.budget, KEY)

    def test_preflight_request_settlement_and_cached_replay(self):
        schema = wire_format.research_wire_schema()
        before = json.dumps(schema)
        with patch(NETWORK, side_effect=[reply({'input_tokens':1000}), reply(response())]) as send:
            result = self.client.message('system', '공고', output_schema=schema, preflight=True)
            self.assertEqual(answer_text(result), '{"ok":true}')
            self.assertGreaterEqual(self.client.response_ms, 0)
            self.assertEqual(self.client.message('system', '공고', output_schema=schema), result)
            self.assertTrue(self.client.last_cached)
            self.assertIsNone(self.client.response_ms)
        count, generate = [call.args[0] for call in send.call_args_list]
        self.assertEqual(count.full_url, 'https://api.openai.com/v1/responses/input_tokens')
        self.assertEqual(generate.full_url, 'https://api.openai.com/v1/responses')
        self.assertEqual(generate.get_header('Authorization'), 'Bearer ' + KEY)
        self.assertNotIn('X-api-key', generate.headers)
        body = json.loads(generate.data)
        self.assertEqual(body['model'], LUNA)
        self.assertEqual(body['reasoning'], {'effort':'none'})
        self.assertFalse(body['store'])
        self.assertEqual(body['text'], json.loads(count.data)['text'])
        self.assertTrue(body['text']['format']['strict'])
        self.assertEqual(body['text']['format']['schema']['properties']['wire_version']['type'], 'string')
        self.assertEqual(json.dumps(schema), before)
        row, = self.budget.summary()['requests']
        self.assertEqual((row['model'], row['charged_microdollars']), (LUNA, 74))

    def test_archive_replays_original_model_after_switch(self):
        with patch(NETWORK,return_value=reply(response())):
            self.client.message('system', '공고')
        with patch.dict(os.environ, BENEFIT_AI_MODEL=HAIKU):
            self.assertEqual(evaluation._saved_draft(self.root,self.root,self.client.last_request_id),
                             ({'ok':True},None))

    def test_all_kinds_and_variants(self):
        for kind in wire_format.WIRES:
            payload = self.client.payload('s','u',8192,wire_format.schema_for(kind,None),'adaptive-high')
            body = self.client.provider.encode(payload)
            self.assertEqual(body['reasoning'], {'effort':'high'})
            self.assertEqual(body['max_output_tokens'], 8192)
            self.assertNotIn('thinking', body)
            self.assertNotIn('tools', body)

    def test_no_key_fallback_or_unknown_model(self):
        with patch.dict(os.environ, {'BENEFIT_AI_CLOUD':'1','ANTHROPIC_API_KEY':KEY,
                                     'OPENAI_API_KEY':''}), patch.object(cloud_daily,'trusted_environment'):
            with self.assertRaises(ValueError):
                configured_key(self.root)
            os.environ['OPENAI_API_KEY'] = KEY
            self.assertEqual(configured_key(self.root), KEY)
            os.environ['BENEFIT_AI_MODEL'] = 'https://untrusted.invalid'
            with self.assertRaises(ValueError):
                configured_key(self.root)

    def test_search_only_reads_provider_sources(self):
        item = dict(type='web_search_call', status='completed',
                    action=dict(type='search', sources=[dict(type='url', url='https://www.seoul.go.kr/')]))
        text = dict(type='message',role='assistant',
                    content=[dict(type='output_text', text='https://invented.invalid/')])
        with patch(NETWORK, return_value=reply(response(output=[item,text]))) as send:
            result = self.client.web_search(web_search.build_discovery('서울시',datetime.now().astimezone()))
        body = json.loads(send.call_args.args[0].data)
        self.assertEqual(body['max_tool_calls'],2)
        self.assertEqual(body['tool_choice'],'required')
        self.assertEqual(body['include'],['web_search_call.action.sources'])
        self.assertEqual(web_search.result_urls(result),['https://www.seoul.go.kr/'])
        self.assertEqual(web_search.searches_used(result),1)
        self.assertEqual(self.budget.summary()['confirmed_microdollars'],10074)
        with self.assertRaises(ValueError):
            self.client.provider.decode(response(output=[item]*3), LUNA, 2)

    def test_refusal_and_incomplete_never_parse(self):
        for result in (response(status='incomplete',incomplete_details={'reason':'max_output_tokens'}),
                       response(output=[dict(type='message',role='assistant',content=[dict(type='refusal')])])):
            with self.assertRaises(ValueError):
                answer_text(provider_for(LUNA).decode(result,LUNA,0))

    def test_report_prices_original_model_and_rejects_unaccounted_cache(self):
        run = self.root / 'run'
        run.mkdir()
        usage = response()['usage']
        (run/'metadata.json').write_text(json.dumps(dict(model=LUNA,usage=usage)))
        with patch.object(variant_trial,'TRIAL_RUNS',self.root), patch.dict(os.environ,BENEFIT_AI_MODEL=HAIKU):
            self.assertEqual(variant_trial._run_report('run')['microdollars'],74)
        usage['input_tokens_details']['cache_write_tokens'] = 800
        with patch(NETWORK,return_value=reply(response(usage=usage))):
            with self.assertRaises(TrialError):
                self.client.message('system','공고')
        self.assertTrue(self.budget.summary()['halted'])

    def test_wrong_model_halts_without_retry(self):
        with patch(NETWORK, return_value=reply(response(model='gpt-6-other'))) as send:
            for _ in range(2):
                with self.assertRaises(TrialError):
                    self.client.message('system','공고')
            self.assertEqual(send.call_count,1)
        self.assertTrue(self.budget.summary()['halted'])
        self.assertGreater(self.budget.summary()['exposure_microdollars'],0)

    def test_model_change_preserves_ledger_and_separates_probes(self):
        schema = wire_format.research_wire_schema()
        with patch.dict(os.environ, BENEFIT_AI_MODEL=HAIKU):
            original = contract_fingerprint(ROOT,'research')
            claude = AIClient(self.root,self.budget,KEY)
            with patch(NETWORK,return_value=reply(dict(model=HAIKU,usage=dict(input_tokens=100,output_tokens=1)))):
                claude.grammar_probe(schema)
        first = self.budget.summary()['requests'][0]
        self.assertNotEqual(original,contract_fingerprint(ROOT,'research'))
        with patch(NETWORK,return_value=reply(response())) as send:
            self.assertFalse(self.client.grammar_probe(schema)['cached'])
            self.assertTrue(self.client.grammar_probe(schema)['cached'])
            self.assertEqual(send.call_count,1)
        old, new = self.budget.summary()['requests']
        self.assertEqual(old,first)
        self.assertEqual(new['model'],LUNA)
        self.assertEqual(self.budget.summary()['confirmed_microdollars'],85)
