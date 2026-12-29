"""Structured-output wire contracts for Claude requests. No network.

The model writes only what it has to judge. The host keeps candidate IDs, titles,
snapshot IDs, claim references and exact quotes, then rebuilds the unchanged v3 research
and topic contracts so every existing local gate still runs on the result.

Anthropic structured outputs allow at most 16 union-typed parameters and 24 optional
parameters per request and do not support minLength/maxLength/minimum/maximum.
Schemas built here are checked against those limits before any paid request.

Beyond those limits the provider caps the compiled grammar size. On 2026-11-06 the
research schema with 14 unions and 5 regex patterns was rejected with HTTP 400
"The compiled grammar is too large" although count_tokens accepted it. Unions are
documented as exponentially expensive, so both schemas now use zero unions and zero
patterns; the host enforces the removed constraints before rebuilding v3 drafts.

The union-free version was rejected the same way: 15 distinct fact shapes, a 25-name
enum and repeated nested evidence still compiled too large. Research facts are now one
generic slot shape repeated in an array; field-specific value rules are host checks.
A paid grammar probe (claude_trial) verifies each new schema before real requests.
"""
from copy import deepcopy
from datetime import date
import json
from pathlib import Path
import re

from .daily_topics import TITLES
from .research_guard import FIELDS, REQUIRED_FIELDS, SEMANTIC_FIELDS
from .topic_semantics import FACETS

PROJECT = Path(__file__).resolve().parents[1]
RESEARCH_WIRE = 'research-wire-v1'
TOPIC_WIRE = 'topic-wire-v1'
GROCERY_WIRE = 'grocery-wire-v1'
HEALTH_WIRE = 'health-note-wire-v1'
FESTIVAL_WIRE = 'festival-wire-v1'
NOTICE_TRIAGE_WIRE = 'notice-triage-wire-v1'
FESTIVAL_CHECK_WIRE = 'festival-check-wire-v1'
BENEFIT_WIRE = 'benefit-wire-v1'
SUBSCRIPTION_WIRE = 'subscription-wire-v1'
# v2 (2026-11-28): same fields. The v1 grammar probe was paid on 11-26 but its cached answer and pass record were
# written after the runtime save and lost, so every later run hit "completed response missing" for the same probe.
# A new version is a new schema and a new probe (about $0.0001 once, approved "(나)"); the missing-response stop stays.
OPS_REVIEW_WIRE = 'ops-review-wire-v2'
UNION_LIMIT = 16
OPTIONAL_LIMIT = 24
GRAMMAR_UNION_LIMIT = 0
GRAMMAR_PATTERN_LIMIT = 0
UNSUPPORTED = {'minLength', 'maxLength', 'minimum', 'maximum', 'multipleOf', 'maxItems', 'uniqueItems',
               'exclusiveMinimum', 'exclusiveMaximum', 'not', 'oneOf', 'if', 'then', 'else'}
OPTIONAL_FIELDS = tuple(f for f in FIELDS if f not in REQUIRED_FIELDS)
# Host-side format checks; never sent as schema patterns.
DATE_OR_EMPTY = '^([0-9]{4}-[0-9]{2}-[0-9]{2})?$'
TIMESTAMP_OR_EMPTY = '^([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(:[0-9]{2})?(Z|[+-][0-9]{2}:[0-9]{2}))?$'
# A deadline written as a date only is that whole KST day. DAY_END is the marker auto_publish reads
# back as "no time was written" (approved 2026-11-14).
DAY_START, DAY_END = 'T00:00:00+09:00', 'T23:59:59+09:00'
# Reason the host writes when the model left an unknown fact without one (approved 2026-11-14).
NO_REASON = '모델이 이유를 적지 않음'
FACT_STATUSES = ['supported', 'disputed', 'unknown']
TEXT_FIELDS = ('cost_details', 'payment_conditions', 'selection', 'application_method',
               'cancellation', 'restrictions', 'summary', 'conditions')
SCOPES = ('restricted', 'unrestricted', 'disputed')
FEES = ('free', 'paid', 'conditional')
# 2026-11-25: who may apply, and what the source says about the offer having stopped.
APPLICANTS = ('individual', 'organization', 'both')
CLOSURES = ('ended', 'cancelled', 'full')
ERROR_CODES = ['missing_input', 'policy_blocked', 'environment_unavailable', 'tool_failure', 'budget_exhausted']
STATUSES = ['completed', 'partial', 'blocked', 'failed']
SENTENCE = re.compile(r'.+?(?:[.!?。](?=\s|$)|$)')


def _object(properties):
    """Every property is required: optional properties count against the provider limit."""
    return {'type': 'object', 'properties': properties, 'required': list(properties), 'additionalProperties': False}


def _string():
    return {'type': 'string'}


def _errors():
    return {'type': 'array', 'items': _object({'code': {'enum': ERROR_CODES}, 'message': _string(),
                                               'candidate_id': _string()})}


def limits(schema):
    """Count union-typed parameters, optional parameters and unsupported keywords."""
    counts = {'unions': 0, 'optional': 0, 'patterns': 0, 'unsupported': set()}
    def walk(node):
        if isinstance(node, list):
            for child in node:
                walk(child)
            return
        if not isinstance(node, dict):
            return
        counts['unsupported'] |= UNSUPPORTED & set(node)
        if 'anyOf' in node or isinstance(node.get('type'), list):
            counts['unions'] += 1
        if 'pattern' in node:
            counts['patterns'] += 1
        if node.get('type') == 'object':
            if node.get('additionalProperties') is not False:
                counts['unsupported'].add('additionalProperties')
            counts['optional'] += len(set(node.get('properties', {})) - set(node.get('required', [])))
        if node.get('type') == 'array' and node.get('minItems', 0) not in (0, 1):
            counts['unsupported'].add('minItems')
        for key, child in node.items():
            if key in ('properties',):
                walk(list(child.values()))
            elif isinstance(child, (dict, list)):
                walk(child)
    walk(schema)
    counts['unsupported'] = sorted(counts['unsupported'])
    return counts


def check_limits(schema):
    found = limits(schema)
    if (found['unions'] > min(UNION_LIMIT, GRAMMAR_UNION_LIMIT) or found['patterns'] > GRAMMAR_PATTERN_LIMIT
            or found['optional'] > OPTIONAL_LIMIT or found['unsupported']):
        raise ValueError('structured output schema exceeds provider limits: ' + json.dumps(found))
    return found


# ---------------------------------------------------------------- research

def segments(body, prefix):
    """Split a body into sentence-like slices. Every text is an exact substring of body."""
    rows = []
    for line in re.finditer(r'[^\n]+', body):
        for match in SENTENCE.finditer(line.group()):
            text = match.group().strip()
            if text:
                rows.append({'id': f'{prefix}s{len(rows) + 1}', 'text': text})
    return rows


def research_model_input(host):
    """Replace each body with numbered segments; the host input itself is unchanged."""
    wire = deepcopy(host)
    for index, doc in enumerate(wire['documents'], 1):
        doc['segments'] = segments(doc.pop('body'), f'd{index}')
        doc.pop('body_hash', None)
        doc.pop('hash_algorithm', None)
    return wire


def segment_map(host):
    result = {}
    for index, doc in enumerate(host['documents'], 1):
        for row in segments(doc['body'], f'd{index}'):
            result[row['id']] = (doc['id'], row['text'])
    return result


def _districts():
    data = json.loads((PROJECT/'districts.json').read_text())
    return [d['name'] for d in data['districts']]


def research_wire_schema():
    """Static schema: one generic fact shape, no unions, patterns or field-specific branches.

    Slots per field: text fields and fee_status use `text`; eligibility uses text=scope,
    items=required and not_confirmed; periods use start/end; capacity uses number;
    districts use items; published_at uses start (YYYY-MM-DD). Unused slots are empty. research_from_wire enforces all of it.
    """
    text, texts = _string(), {'type': 'array', 'items': _string()}
    # Output is generated in property order: evidence first, then values, then the verdict
    # (grounding before judging; thinking is off, so this order is the model's reasoning order).
    fact = _object({'field': {'enum': list(FIELDS)}, 'segment_ids': texts, 'text': text,
                    'items': texts, 'not_confirmed': texts, 'start': text, 'end': text,
                    'number': {'type': 'integer'}, 'unknown_reason': text, 'status': {'enum': FACT_STATUSES}})
    record = _object({'candidate_id': _string(), 'research_status': {'enum': STATUSES},
                      'stop_reason': {'enum': ['sufficient_evidence', 'budget_exhausted', 'access_blocked',
                                               'unsupported_document', 'unresolved_conflict', 'tool_failure']},
                      'facts': {'type': 'array', 'items': fact}})
    schema = _object({'wire_version': {'enum': [RESEARCH_WIRE]}, 'status': {'enum': STATUSES},
                      'errors': _errors(), 'records': {'type': 'array', 'items': record}})
    check_limits(schema)
    return schema


def _fact_value(field, fact):
    """Field-specific value rules that used to live in the grammar."""
    if field in TEXT_FIELDS:
        if not fact['text'].strip():
            raise ValueError('known text fact is empty')
        return fact['text']
    if field == 'fee_status':
        if fact['text'] not in FEES:
            raise ValueError('invalid fee_status')
        return fact['text']
    if field == 'applicant':
        if fact['text'] not in APPLICANTS:
            raise ValueError('invalid applicant')
        return fact['text']
    if field == 'closure':
        if fact['text'] not in CLOSURES:
            raise ValueError('invalid closure')
        return fact['text']
    if field == 'eligibility':
        if fact['text'] not in SCOPES:
            raise ValueError('invalid eligibility scope')
        return {'scope': fact['text'], 'required': list(fact['items']), 'not_confirmed': list(fact['not_confirmed'])}
    if field == 'event_period':
        if any(not re.fullmatch(DATE_OR_EMPTY, fact[key]) for key in ('start', 'end')):
            raise ValueError('invalid period format')
        return {key: fact[key] or None for key in ('start', 'end')}
    if field == 'application_period':
        value = {}
        for key, whole_day in (('start', DAY_START), ('end', DAY_END)):
            raw = fact[key]
            if raw and re.fullmatch(DATE_OR_EMPTY, raw):
                try:
                    date.fromisoformat(raw)
                except ValueError:
                    raise ValueError('invalid period format') from None
                raw += whole_day
            elif not re.fullmatch(TIMESTAMP_OR_EMPTY, raw):
                raise ValueError('invalid period format')
            value[key] = raw or None
        return value
    if field == 'published_at':
        if not re.fullmatch(DATE_OR_EMPTY, fact['start']) or not fact['start'] or fact['end']:
            raise ValueError('invalid period format')
        date.fromisoformat(fact['start'])
        return fact['start']
    if field == 'capacity':
        return fact['number']
    if field == 'districts':
        if not fact['items'] or any(name not in _districts() for name in fact['items']):
            raise ValueError('known districts must be non-empty Seoul district names')
        return list(fact['items'])
    raise ValueError('availability may only be unknown')


def research_from_wire(wire, host):
    """Rebuild a v3 compact draft. Unknown evidence segments are rejected, never dropped."""
    if wire.get('wire_version') != RESEARCH_WIRE:
        raise ValueError('research wire version mismatch')
    pieces = segment_map(host)
    records = []
    for record in wire['records']:
        by_field = {}
        for fact in record['facts']:
            if fact['field'] in by_field:
                raise ValueError('duplicate fact field')
            by_field[fact['field']] = fact
        # The semantic fields may be left out; answers from before 2026-11-25 have none.
        if set(by_field) - set(FIELDS) or set(FIELDS) - set(SEMANTIC_FIELDS) - set(by_field):
            raise ValueError('missing fact field')
        facts = []
        for field in FIELDS:
            if field not in by_field:
                continue
            fact = by_field[field]
            if fact['status'] == 'unknown':
                if field in OPTIONAL_FIELDS:
                    continue
                # An unknown carries no value or evidence, so a missing reason is filled in here
                # instead of rejecting the other facts of the answer.
                facts.append({'field': field, 'value': None, 'status': 'unknown', 'evidence': [],
                              'unknown_reason': fact['unknown_reason'].strip() or NO_REASON})
                continue
            if not fact['segment_ids']:
                raise ValueError('known fact without evidence')
            value = _fact_value(field, fact)
            evidence, seen = [], set()
            for sid in fact['segment_ids']:
                if sid not in pieces:
                    raise ValueError('unknown evidence segment')
                if sid in seen:
                    continue
                seen.add(sid)
                doc_id, text = pieces[sid]
                evidence.append({'source_ref': doc_id, 'quote': text, 'locator': sid})
            facts.append({'field': field, 'value': value, 'status': fact['status'], 'evidence': evidence,
                          'unknown_reason': None})
        records.append({'candidate_id': record['candidate_id'], 'research_status': record['research_status'],
                        'facts': facts, 'stop_reason': record['stop_reason']})
    errors = [dict(e, candidate_id=e['candidate_id'] or None) for e in wire['errors']]
    return {'schema_version': 'research-extraction-v3', 'status': wire['status'], 'errors': errors, 'records': records}


# ---------------------------------------------------------------- topics

def _title_facets(topic):
    return {name for name, pattern in FACETS.items() if re.search(pattern, TITLES[topic])}


def eligible_items(host):
    """Topic -> item IDs whose host editorial basis supports the topic and its fixed title."""
    allowed = [t for t in host.get('allowed_topic_ids', list(TITLES)) if t in TITLES]
    result = {}
    for topic in allowed:
        ids = [item['item_id'] for item in host['approved_items']
               if item.get('display_eligible') is True and isinstance(item.get('topic_basis'), dict)
               and topic in item['topic_basis'].get('topic_ids', [])
               and _title_facets(topic) <= set(item['topic_basis'].get('title_facets', []))]
        if ids:
            result[topic] = ids
    return result


def topic_choices(host):
    """Model-input hint: which items each topic may hold today. It replaces the per-day item enums the
    schema used to carry; topic_from_wire still rejects any pair outside it."""
    return [{'topic_id': topic, 'item_ids': ids} for topic, ids in eligible_items(host).items()]


def topic_wire_schema(host=None):
    """The same schema every day (2026-11-14): topic IDs are the fixed TITLES and item IDs are plain
    strings, like the pick schemas. Until then the item enums followed the day's approved items, so
    every day compiled a new grammar and paid a new probe, and the enum grew with the item list.
    topic_from_wire rejects ineligible topics, pairs and unknown items; ai_contract.validate rejects
    unknown excluded items. With a host, stops before any request when no topic has eligible items."""
    if host is not None and not eligible_items(host):
        raise ValueError('no topic has eligible items; no request needed')
    defs = {'excluded': {'type': 'array', 'items': _object({'item_id': _string(), 'reason': _string()})}}
    excluded = {'$ref': '#/$defs/excluded'}
    card = _object({'topic_id': {'enum': list(TITLES)},
                    'item_links': {'type': 'array', 'minItems': 1,
                                   'items': _object({'item_id': _string(), 'reason': _string(),
                                                     'match_type': {'enum': ['explicit', 'contextual']}})},
                    'excluded_items': excluded})
    schema = _object({'wire_version': {'enum': [TOPIC_WIRE]}, 'status': {'enum': STATUSES}, 'errors': _errors(),
                      'topics': {'type': 'array', 'items': card}, 'excluded_items': excluded})
    schema['$defs'] = defs
    check_limits(schema)
    return schema


def topic_from_wire(wire, host):
    """Attach host-owned title, snapshot and basis claim IDs; then the usual gates run."""
    if wire.get('wire_version') != TOPIC_WIRE:
        raise ValueError('topic wire version mismatch')
    items = {item['item_id']: item for item in host['approved_items']}
    choices = eligible_items(host)
    titles = host.get('allowed_topic_titles') or TITLES
    topics = []
    for card in wire['topics']:
        links = []
        if card['topic_id'] not in choices:
            raise ValueError('topic not eligible')
        for link in card['item_links']:
            if link['item_id'] not in choices[card['topic_id']]:
                raise ValueError('item not eligible for topic')
            basis = items[link['item_id']]['topic_basis']
            links.append({'item_id': link['item_id'], 'evidence_claim_ids': list(basis['evidence_claim_ids']),
                          'reason': link['reason'], 'match_type': link['match_type']})
        topics.append({'schema_version': 'topic-draft-v1', 'topic_id': card['topic_id'],
                       'title': titles[card['topic_id']], 'item_links': links, 'profile_conditions': [],
                       'excluded_items': [deepcopy(x) for x in card['excluded_items']
                                          if x['item_id'] not in {l['item_id'] for l in links}],
                       'snapshot_id': host['snapshot_id'],
                       'audit': None})
    errors = [dict(e, candidate_id=e['candidate_id'] or None) for e in wire['errors']]
    return {'schema_version': 'trial-result-v1', 'mode': host['mode'], 'status': wire['status'],
            'errors': errors, 'topics': topics,
            # An item may fit several candidate topics; one the model placed in any card is not excluded.
            'excluded_items': [deepcopy(x) for x in wire['excluded_items']
                               if x['item_id'] not in {l['item_id'] for t in topics for l in t['item_links']}]}


def grocery_wire_schema(host):
    """Summary plus picks. Ids are plain strings so the schema (and its one grammar probe) stays the same
    every day; grocery_pick.review rejects ids outside today's candidates."""
    pick = _object({'id': _string(), 'menu': _string()})
    schema = _object({'wire_version': {'enum': [GROCERY_WIRE]}, 'summary': _string(),
                      'picks': {'type': 'array', 'items': pick}})
    check_limits(schema)
    return schema


def grocery_from_wire(wire, host):
    if not isinstance(wire, dict) or wire.get('wire_version') != GROCERY_WIRE or set(wire) != {'wire_version', 'summary', 'picks'}:
        raise ValueError('grocery wire contract mismatch')
    return {'summary': wire['summary'], 'picks': wire['picks']}


def health_wire_schema(host):
    """One sentence and its page quotes; the same schema every day (one grammar probe)."""
    from .health_notes import STATUSES
    # Quotes first so the status and sentence are written from them (generation follows property order).
    schema = _object({'wire_version': {'enum': [HEALTH_WIRE]}, 'quotes': {'type': 'array', 'items': _string()},
                      'status': {'enum': list(STATUSES)}, 'sentence': _string()})
    check_limits(schema)
    return schema


def health_from_wire(wire, host):
    if not isinstance(wire, dict) or wire.get('wire_version') != HEALTH_WIRE \
            or set(wire) != {'wire_version', 'status', 'sentence', 'quotes'}:
        raise ValueError('health wire contract mismatch')
    return {'status': wire['status'], 'sentence': wire['sentence'], 'quotes': wire['quotes']}


def _pick_wire_schema(version):
    """Summary plus id/line picks (festival and benefit picks, 2026-11-14). Ids are plain strings so the
    schema stays the same every day (one grammar probe); review() rejects ids outside today's candidates."""
    pick = _object({'id': _string(), 'line': _string()})
    schema = _object({'wire_version': {'enum': [version]}, 'summary': _string(),
                      'picks': {'type': 'array', 'items': pick}})
    check_limits(schema)
    return schema


def _pick_from_wire(wire, version):
    if not isinstance(wire, dict) or wire.get('wire_version') != version or set(wire) != {'wire_version', 'summary', 'picks'}:
        raise ValueError(version + ' contract mismatch')
    return {'summary': wire['summary'], 'picks': wire['picks']}


def festival_wire_schema(host):
    return _pick_wire_schema(FESTIVAL_WIRE)


def benefit_wire_schema(host):
    return _pick_wire_schema(BENEFIT_WIRE)


def subscription_wire_schema(host):
    return _pick_wire_schema(SUBSCRIPTION_WIRE)


PICK_WIRES = {'festival': FESTIVAL_WIRE, 'benefit': BENEFIT_WIRE, 'subscription': SUBSCRIPTION_WIRE}


def festival_from_wire(wire, host):
    return _pick_from_wire(wire, FESTIVAL_WIRE)


def benefit_from_wire(wire, host):
    return _pick_from_wire(wire, BENEFIT_WIRE)


def subscription_from_wire(wire, host):
    from .subscription_pick import _names
    draft = _pick_from_wire(wire, SUBSCRIPTION_WIRE)
    if not isinstance(draft['picks'], list) or not isinstance(draft['summary'], str):
        return draft
    if any(not isinstance(p, dict) or not isinstance(p.get('id'), str)
           or not isinstance(p.get('line'), str) for p in draft['picks']):
        return draft
    if not any('순위' in text for text in [draft['summary'], *(p['line'] for p in draft['picks'])]):
        return draft
    rows = {c['id']: c for c in (host or {}).get('candidates', [])}
    if not draft['picks'] or any(p['id'] not in rows for p in draft['picks']):
        return draft
    chosen = [rows[p['id']] for p in draft['picks']]

    def expand(text, candidates):
        # 두 단계가 한 단지에 모두 남아 있을 때만 표기를 풀고 기존 검사를 거친다.
        if all({'1순위', '2순위'} <= {s['label'] for s in c['steps']} for c in candidates):
            return re.sub(r'(?<![0-9A-Za-z])1\s*[·ㆍ/]\s*2순위', '1순위·2순위', text)
        return text

    def clause(match):
        text = match.group()
        named = [c for c in chosen if any(n in text for n in _names(c['name']))]
        return expand(text, named or chosen)

    return dict(summary=re.sub(r'[^.!?,]+', clause, draft['summary']),
                picks=[dict(p, line=expand(p['line'], [c])) for p, c in zip(draft['picks'], chosen)])


def notice_triage_wire_schema(host):
    """One reason per notice id (stage 2, 2026-11-20). Same schema every day: one grammar probe."""
    from .notice_triage import REASONS
    row = _object({'id': _string(), 'reason': {'enum': list(REASONS)}})
    schema = _object({'wire_version': {'enum': [NOTICE_TRIAGE_WIRE]}, 'results': {'type': 'array', 'items': row}})
    check_limits(schema)
    return schema


def notice_triage_from_wire(wire, host):
    if not isinstance(wire, dict) or wire.get('wire_version') != NOTICE_TRIAGE_WIRE or set(wire) != {'wire_version', 'results'}:
        raise ValueError('notice triage wire contract mismatch')
    return {'results': wire['results']}


def festival_check_wire_schema(host):
    """Quotes first, then the status read from them (stage 2, 2026-11-20). Same schema every day."""
    from .festival_check import STATUSES
    row = _object({'id': _string(), 'quotes': {'type': 'array', 'items': _string()}, 'status': {'enum': list(STATUSES)}})
    schema = _object({'wire_version': {'enum': [FESTIVAL_CHECK_WIRE]}, 'results': {'type': 'array', 'items': row}})
    check_limits(schema)
    return schema


def festival_check_from_wire(wire, host):
    if not isinstance(wire, dict) or wire.get('wire_version') != FESTIVAL_CHECK_WIRE or set(wire) != {'wire_version', 'results'}:
        raise ValueError('festival check wire contract mismatch')
    return {'results': wire['results']}


def ops_review_wire_schema(host):
    """Reference and copied quote first, then the issue code (phase F, 2026-11-25). No free text."""
    from .ops_review import ISSUES
    row = _object({'ref': _string(), 'field': _string(), 'quote': _string(), 'issue': {'enum': list(ISSUES)}})
    schema = _object({'wire_version': {'enum': [OPS_REVIEW_WIRE]}, 'findings': {'type': 'array', 'items': row}})
    check_limits(schema)
    return schema


def ops_review_from_wire(wire, host):
    if not isinstance(wire, dict) or wire.get('wire_version') != OPS_REVIEW_WIRE or set(wire) != {'wire_version', 'findings'}:
        raise ValueError('ops review wire contract mismatch')
    return {'findings': wire['findings']}


def _verify_schema(host):
    from .verify_contract import wire_schema
    return wire_schema()


def _verify_from_wire(wire, host):
    from .verify_contract import from_wire as verify_from_wire
    return verify_from_wire(wire, host)


# kind -> (wire version, schema(host), from_wire(wire, host), decoder functions).
# One row per model task. A new kind adds a row here and one in claude_trial.KINDS; nothing else
# branches on the kind name. `decoders` are the host rules that turn the model's answer back into
# the draft contract; contract_fingerprint hashes their source so a rule change is noticed for
# that kind only.
WIRES = {
    'research': (RESEARCH_WIRE, lambda host: research_wire_schema(), research_from_wire,
                 (segments, research_model_input, _fact_value, research_from_wire)),
    'topic': (TOPIC_WIRE, topic_wire_schema, topic_from_wire, (eligible_items, topic_from_wire)),
    'verify': ('verify-wire-v1', _verify_schema, _verify_from_wire, ()),
    'grocery': (GROCERY_WIRE, grocery_wire_schema, grocery_from_wire, (grocery_from_wire,)),
    'health': (HEALTH_WIRE, health_wire_schema, health_from_wire, (health_from_wire,)),
    'festival': (FESTIVAL_WIRE, festival_wire_schema, festival_from_wire, (_pick_from_wire,)),
    'benefit': (BENEFIT_WIRE, benefit_wire_schema, benefit_from_wire, (_pick_from_wire,)),
    'subscription': (SUBSCRIPTION_WIRE, subscription_wire_schema, subscription_from_wire, (_pick_from_wire, subscription_from_wire)),
    'notice_triage': (NOTICE_TRIAGE_WIRE, notice_triage_wire_schema, notice_triage_from_wire, (notice_triage_from_wire,)),
    'festival_check': (FESTIVAL_CHECK_WIRE, festival_check_wire_schema, festival_check_from_wire, (festival_check_from_wire,)),
    'ops_review': (OPS_REVIEW_WIRE, ops_review_wire_schema, ops_review_from_wire, (ops_review_from_wire,)),
}


def schema_for(kind, host):
    return WIRES[kind][1](host)


def from_wire(kind, wire, host):
    return WIRES[kind][2](wire, host)
