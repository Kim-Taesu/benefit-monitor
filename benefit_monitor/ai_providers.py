"""Approved model adapters. The original ledger model identifies the historical baseline."""
from decimal import Decimal
import os
import re

HAIKU = 'claude-haiku-5-5'
LUNA = 'gpt-6-luna'
API_VERSION = '2023-06-01'


def strict_schema(node):
    # Existing wire enums are string-only. Responses requires an explicit type.
    if not isinstance(node, dict):
        return node
    result = {key: strict_schema(value) for key, value in node.items()}
    if 'enum' in result and 'type' not in result:
        if not all(isinstance(item, str) for item in result['enum']):
            raise ValueError('untyped non-string enum')
        result['type'] = 'string'
    return result


class Anthropic:
    name = 'Anthropic'
    model_object_field = 'type'
    origin = 'https://api.anthropic.com'
    secret = 'ANTHROPIC_API_KEY'
    key_file = '.env.claude'
    endpoint = '/v1/messages'
    count_endpoint = '/v1/messages/count_tokens'
    models_endpoint = '/v1/models?limit=100'
    output_rate = Decimal('0.50')
    input_ceiling = Decimal('0.10')

    def headers(self, key):
        return {'x-api-key': key, 'anthropic-version': API_VERSION}

    def encode(self, payload):
        return payload

    def count_body(self, payload):
        return {k:v for k,v in payload.items() if k != 'max_tokens'}

    def decode(self, result, model, searches):
        if result.get('model') != model:
            raise ValueError('model mismatch')
        return result

    def input_cost(self, usage):
        if any(usage.get(k, 0) for k in ('cache_creation_input_tokens','cache_read_input_tokens')):
            raise ValueError('unexpected cache pricing')
        return Decimal(usage['input_tokens']) * self.input_ceiling


class OpenAI:
    name = 'OpenAI'
    model_object_field = 'object'
    origin = 'https://api.openai.com'
    secret = 'OPENAI_API_KEY'
    key_file = '.env.openai'
    endpoint = '/v1/responses'
    count_endpoint = '/v1/responses/input_tokens'
    models_endpoint = '/v1/models'
    output_rate = Decimal('0.50')
    input_ceiling = Decimal('0.125')  # includes default 30 minute cache writes

    def headers(self, key):
        return {'Authorization': 'Bearer ' + key}

    def encode(self, payload):
        config = payload.get('output_config', {})
        body = dict(model=payload['model'], instructions=payload['system'],
                    input=payload['messages'][0]['content'], max_output_tokens=payload['max_tokens'],
                    reasoning={'effort': config.get('effort', 'none')}, store=False, service_tier='default')
        if 'format' in config:
            body['text'] = {'format': dict(type='json_schema', name='benefit', strict=True,
                                         schema=strict_schema(config['format']['schema']))}
        if payload.get('tools'):
            tool, = payload['tools']
            body.update(tools=[{'type':'web_search', 'user_location':tool['user_location']}],
                        max_tool_calls=tool['max_uses'], include=['web_search_call.action.sources'])
            if payload.get('tool_choice'):
                body['tool_choice'] = 'required'
        return body

    def count_body(self, payload):
        body = self.encode(payload)
        return {k:body[k] for k in ('model','instructions','input','reasoning','text') if k in body}

    def decode(self, result, model, searches):
        if not re.fullmatch(re.escape(model) + r'(?:-\d{4}-\d{2}-\d{2})?', result['model']):
            raise ValueError('model mismatch')
        if result.get('service_tier') not in (None, 'default') or result.get('error'):
            raise ValueError('unexpected response tier or failure')
        reason = 'end_turn'
        if result['status'] == 'incomplete':
            reason = 'max_tokens' if result['incomplete_details']['reason'] == 'max_output_tokens' else 'refusal'
        elif result['status'] != 'completed':
            raise ValueError('unexpected response status')
        if not isinstance(result['output'], list):
            raise ValueError('invalid output')
        content = []
        used = 0
        for item in result['output']:
            if item['type'] == 'reasoning':
                continue
            if item['type'] == 'web_search_call':
                used += 1
                if used > searches or item['action']['type'] != 'search':
                    raise ValueError('unexpected search action')
                # Never use model text or citations as retrieved sources.
                sources = item['action'].get('sources') or []
                rows = [dict(type='web_search_result', url=s['url'], title=s.get('title',''))
                        for s in sources if s.get('type') == 'url']
                if item['status'] == 'completed':
                    content.append(dict(type='web_search_tool_result', content=rows))
                continue
            if item['type'] != 'message' or item['role'] != 'assistant':
                raise ValueError('unexpected response item')
            for part in item['content']:
                if part['type'] == 'refusal':
                    reason = 'refusal'
                elif part['type'] == 'output_text' and isinstance(part['text'], str):
                    content.append(dict(type='text', text=part['text']))
                else:
                    raise ValueError('unexpected response part')
        usage = dict(result['usage'])
        if used:
            usage['server_tool_use'] = {'web_search_requests': used}
        return dict(model=model, usage=usage, content=content, stop_reason=reason)

    def input_cost(self, usage):
        details = usage['input_tokens_details']
        reads = details['cached_tokens']
        writes = details.get('cache_write_tokens', 0)
        if (any(type(n) is not int or n < 0 for n in (reads, writes))
                or reads + writes > usage['input_tokens']
                or (details.get('cache_write_tokens_details') or {}).get('ttl_12h_tokens')):
            raise ValueError('unexpected cache pricing')
        return (Decimal(usage['input_tokens'] - reads - writes) * Decimal('0.10')
                + reads * Decimal('0.01') + writes * self.input_ceiling)


PROVIDERS = {HAIKU: Anthropic(), LUNA: OpenAI()}


def provider_for(model):
    if model not in PROVIDERS:
        raise ValueError('unapproved AI model')
    return PROVIDERS[model]


def token_cost(provider, usage):
    """Microdollars before rounding, excluding separately billed web searches."""
    return provider.input_cost(usage) + usage['output_tokens'] * provider.output_rate


def selected_model():
    model = os.environ.get('BENEFIT_AI_MODEL', HAIKU)
    provider_for(model)
    return model


def recorded_response(raw):
    """Decode the archived response independently of today's model selection."""
    if 'output' not in raw:
        return raw  # original Messages response
    # Replay is only for drafts, never search results.
    model = re.sub(r'-\d{4}-\d{2}-\d{2}$', '', raw.get('model', ''))
    return provider_for(model).decode(raw, model, searches=0)
