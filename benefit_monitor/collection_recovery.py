"""Private first-page recovery. No publishing, merging or scheduled network entry point."""
import base64
import hashlib
import json
import re
from urllib.parse import urlsplit

from .briefing import SEOUL

from . import collection_network as network, cost_policy, eshare_api, operations

ELIGIBLE = frozenset(('government', 'mss_press', 'mafra_press', 'mof_press', 'mmca', 'eshare'))


def transient(failure):
    category = failure.get('category')
    if category == 'timeout':
        return True
    if category == 'connection':
        return failure.get('connection_reset') is True or (
            failure['source'] == 'eshare' and failure.get('error_type') == 'ConnectionResetError')
    return failure['source'] != 'eshare' and category in ('http_502', 'http_503', 'http_504')


def targets(config, snapshot):
    failed = set()
    blocked = set(snapshot['successful_sources'])
    for failure in snapshot['failures']:
        if transient(failure):
            failed.add(failure['source'])
        else:
            blocked.add(failure['source'])
    group = config['collection_network']['timeout_groups']['public_sources']
    return [s for s in config['sources'] if s['id'] in ELIGIBLE and s['id'] in group
            and s['id'] in failed and s['id'] not in blocked]


def _collect(config, selected, now, *, public, api):
    """Spend only a reserved slice. Callers must acquire it before starting the first request."""
    from .cli import listing_rows
    cost_policy.require_free(config)
    if (type(public) is not int or not 0 <= public <= min(95, config['max_http_requests'])
            or type(api) is not int or not 0 <= api <= eshare_api.COLLECT_LIMIT):
        raise ValueError('invalid recovery allowance')
    budget = cost_policy.RequestBudget(max(1, public))
    shared = eshare_api.Budget(api)
    robots, blocked_hosts = {}, set()
    incoming, successes, failures, held = [], [], [], []
    for source in selected:
        key = source['id']
        host = urlsplit(source.get('html_url') or '').netloc
        if key == 'eshare':
            if not api or not eshare_api.key():
                held.append(key)
                continue
        elif budget.used >= public or host in blocked_hosts:
            held.append(key)
            continue
        request = network.Source.from_config(source, config['collection_network'])
        request.public_budget = budget
        request.api_budget = shared
        try:
            try:
                rows = listing_rows(source, now, robots, request)
            except network.Deferred:
                rows = listing_rows(source, now, robots, request)
        except Exception as error:
            if host and not isinstance(robots.get('//' + host), str):
                blocked_hosts.add(host)
            failures.append(dict(source=key, reason=type(error).__name__, **operations.error_info(error)))
        else:
            incoming.extend(rows)
            successes.append(key)
    return dict(incoming=incoming, successful_sources=successes, failures=failures, held=held,
                public_used=budget.used, api_used=shared.used)


def version(config):
    return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()


def metadata(config, snapshot, report, origin, now):
    """Only bounded counters, classification and known source IDs may leave the private snapshot."""
    if report['verified_at'] != snapshot['collected_at'] or not report['collection']['online']:
        raise ValueError('report mismatch')
    expected = {s['id'] for s in config['sources']}
    complete = set(snapshot['successful_sources']) == expected and not snapshot['failures']
    costs = report['cost_policy']
    if (len(origin) != 2 or any(type(n) is not int or n < 1 for n in origin)
            or type(costs['public_http_requests']) is not int
            or type(costs.get('eshare_listing_requests', 0)) is not int
            or not 0 <= costs['public_http_requests'] <= 100
            or not 0 <= costs.get('eshare_listing_requests', 0) <= eshare_api.COLLECT_LIMIT):
        raise ValueError('invalid collection counters')
    return dict(day=now.astimezone(SEOUL).date().isoformat(), origin=list(origin), config=version(config),
                complete=complete, retry=[s['id'] for s in targets(config, snapshot)],
                public=costs['public_http_requests'], api=costs.get('eshare_listing_requests'))


def allowance(config, record, *, public_reserved=0, api_reserved=0, daily_used=None, read_reserved=None):
    """Reserve follow-up reads separately. Unknown API usage never borrows public requests."""
    limit = min(config['max_http_requests'], 95)
    used = record['public']
    if any(type(n) is not int or n < 0 for n in (used, public_reserved, api_reserved)):
        raise ValueError('unknown request usage')
    public = max(0, limit - used - public_reserved)
    api = 0
    if (all(type(n) is int and n >= 0 for n in (record['api'], daily_used, read_reserved))
            and type(record.get('reads')) is int and 0 <= record['reads'] <= eshare_api.READ_DAILY
            and daily_used >= record['api'] + record['reads']
            and read_reserved + record['reads'] <= eshare_api.READ_DAILY):
        api = max(0, min(eshare_api.COLLECT_LIMIT - record['api'] - api_reserved,
                         100 - daily_used - read_reserved - api_reserved))
    return public, api


def decision(config, state, now, origin, blob):
    record = state['record']
    if (not re.fullmatch('[a-f0-9]{40}', blob) or record['blob'] != blob
            or record['origin'] != list(origin) or record['config'] != version(config)
            or record['day'] != now.astimezone(SEOUL).date().isoformat()):
        return 'hold_origin', 0, 0
    retry = record['retry']
    if record['complete'] is True and retry == []:
        return 'skip_complete', 0, 0
    if (record['complete'] is not False or not isinstance(retry, list)
            or not set(retry) <= ELIGIBLE or len(set(retry)) != len(retry)):
        return 'hold_metadata', 0, 0
    if not retry:
        return 'skip_no_transient_failure', 0, 0
    claims = state['claims']
    if blob in claims or any(c['origin'] == list(origin) for c in claims.values()):
        return 'skip_claimed', 0, 0
    public_costs = [state['follow_up'], state['prior_public']] + [c['public'] for c in claims.values()]
    api_costs = [c['api'] for c in claims.values()]
    if any(type(n) is not int or n < 0 for n in public_costs + api_costs):
        return 'hold_budget', 0, 0
    public, api = allowance(config, record, public_reserved=sum(public_costs), api_reserved=sum(api_costs),
                            daily_used=state.get('daily_used'), read_reserved=state.get('read_reserved'))
    if (public and set(retry) - {'eshare'}) or (api and 'eshare' in retry):
        return 'recover_candidates', public, api
    return 'hold_budget', 0, 0


STATE = 'contents/collection-recovery.json'


def read_state(get):
    data = get(STATE + '?ref=briefing-data')
    if data['encoding'] != 'base64' or not re.fullmatch('[a-f0-9]{40}', data['sha']):
        raise ValueError('invalid recovery state')
    return json.loads(base64.b64decode(data['content'])), data['sha']


def _write(store, state, lease):
    from .cloud_state import BRANCH, _blob_sha
    raw = json.dumps(state, sort_keys=True).encode()
    body = dict(message='Record collection recovery limits', branch=BRANCH,
                content=base64.b64encode(raw).decode())
    if lease is not None:
        body['sha'] = lease
    result = store._api(STATE, body)
    if result['content']['sha'] != _blob_sha(raw):
        raise ValueError('unconfirmed recovery state')


def record_upload(store, record):
    """Only the opt-in upload initializes metadata. Never reset same-day claims."""
    try:
        state, lease = read_state(store._api)
    except ValueError as error:
        if 'http_404' not in str(error):
            raise
        state, lease = None, None
    if lease is None or state['record']['day'] < record['day']:
        state = dict(claims={}, follow_up=0, prior_public=0)
    elif state['record']['day'] != record['day']:
        raise ValueError('stale collection')
    elif state['record']['blob'] != record['blob']:
        state['prior_public'] += state['record']['public']
        # A new upload invalidates the separate daily API reconciliation.
        state.pop('daily_used', None)
        state.pop('read_reserved', None)
    if store.lease('collection')[0] != record['blob']:
        raise ValueError('collection changed')
    state['record'] = record
    _write(store, state, lease)


def recover(store, config, now, origin, blob):
    """Not scheduled. A lost write, concurrent winner or changed original stops before HTTP."""
    state, lease = read_state(store._api)
    action, public, api = decision(config, state, now, origin, blob)
    if action != 'recover_candidates':
        return None
    retry = state['record']['retry']
    selected = [s for s in config['sources'] if s['id'] in retry]
    group = config['collection_network']['timeout_groups']['public_sources']
    if ([s['id'] for s in selected] != retry or not set(retry) <= set(group)
            or store.lease('collection')[0] != blob):
        return None
    if 'eshare' not in retry or not api or not eshare_api.key():
        api = 0
    if not set(retry) - {'eshare'}:
        public = 0
    if not public and not api:
        return None
    # Reserve upper bounds permanently, including when the worker exits before reporting usage.
    state['claims'][blob] = dict(origin=list(origin), public=public, api=api)
    _write(store, state, lease)
    if store.lease('collection')[0] != blob:
        return None
    return _collect(config, selected, now, public=public, api=api)
