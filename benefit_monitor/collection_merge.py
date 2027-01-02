"""Private collection recovery. No publication, runtime checkpoint or model calls."""
from copy import deepcopy
from datetime import datetime
import gzip
import json
import os
import re
from urllib.parse import urlsplit

from . import collection_recovery as recovery
from .collection_snapshot import SEOUL, current_snapshot, parse_today
from .validation import validate


def require(condition):
    if not condition:
        raise ValueError('collection recovery verification failed')


def combine(base, delta, record, claim, config, now):
    """Replace only successfully reparsed lists. Never import approvals from a recovery."""
    require(current_snapshot(base, now) is not None and now.tzinfo is not None)
    require(type(delta['schema_version']) is int and delta['schema_version'] == 1)
    require(len(delta['origin']) == 2 and all(type(n) is int and n > 0 for n in delta['origin']))
    require(delta['origin'] == record['origin'] == claim['origin'] and delta['blob'] == record['blob'])
    require(delta['producer'] == claim['producer'] and delta['code'] == claim['code'])
    require(delta['config'] == record['config'] == recovery.version(config))
    at = datetime.fromisoformat(delta['recovered_at'])
    require(at.tzinfo is not None and datetime.fromisoformat(base['collected_at']) <= at <= now)
    require(record['day'] == at.astimezone(SEOUL).date().isoformat())
    sources = {s['id']: s for s in recovery.targets(config, base)}
    require(list(sources) == record['retry'] and record['complete'] is False)
    ok = delta['successful_sources']
    failed = [f['source'] for f in delta['failures']]
    require(isinstance(ok, list) and isinstance(delta['held'], list) and ok)
    require(sorted(ok + failed + delta['held']) == sorted(sources))
    for key, limit in [('public', 95), ('api', 10)]:
        used = delta[key + '_used']
        require(type(used) is int and type(claim[key]) is int and 0 <= used <= claim[key] <= limit)
        if claim[key]:
            require(type(record[key]) is int and 0 <= record[key] <= limit - claim[key])
    require('eshare' not in ok or delta['api_used'] > 0)
    require('eshare' in ok + failed or delta['api_used'] == 0)
    require(len(set(ok) - {'eshare'}) <= delta['public_used'])
    require(isinstance(delta['incoming'], list))
    rows = {}
    for row in delta['incoming']:
        require(set(row) == {'source', 'url', 'title', 'summary', 'needs_recheck'})
        require(row['source'] in ok and row['needs_recheck'] is True)
        item = validate(row, sources, now)
        pattern = sources[item.source].get('article_path_pattern')
        if pattern:
            require(re.fullmatch(pattern, urlsplit(item.url).path))
        rows.setdefault(item.id, row)
    for key in ok:
        require(sources[key].get('allow_empty') or key == 'mmca'
                or any(row['source'] == key for row in rows.values()))
    merged = deepcopy(base)
    for key in ('incoming', 'failures', 'handoffs'):
        merged[key] = [row for row in merged[key] if row['source'] not in ok]
    merged['incoming'].extend(deepcopy(list(rows.values())))
    merged['successful_sources'].extend(ok)
    merged['recovered_at'] = dict.fromkeys(ok, at.isoformat())
    return merged


def encode(data):
    return gzip.compress(json.dumps(data, sort_keys=True, allow_nan=False).encode(), mtime=0)


def upload_recovery(store, config, now, origin, blob, producer, code):
    """The free worker has only the public recipient. It never reads plaintext from the store."""
    result = recovery.recover(store, config, now, origin, blob)
    if not result or not result['successful_sources']:
        return None
    state, lease = recovery.read_state(store._api)
    record = state['record']
    claim = state['claims'][blob]
    require(record['blob'] == blob == store.lease('collection')[0])
    require(record['origin'] == claim['origin'] == list(origin) and 'delta' not in claim)
    require(record['config'] == recovery.version(config) and re.fullmatch('[a-f0-9]{40}', code))
    require(len(producer) == 2 and all(type(n) is int and n > 0 for n in producer))
    delta = dict(result, schema_version=1, origin=list(origin), blob=blob, config=record['config'],
                 recovered_at=now.isoformat(), producer=list(producer), code=code)
    sha = store.write('collection-recovery-' + blob, encode(delta), None)
    claim.update(delta=sha, producer=list(producer), code=code)
    require(store.lease('collection')[0] == blob)
    recovery._write(store, state, lease)
    return sha


def verify_producer(get, blob, claim, now):
    """The second job's name binds both ciphertexts to a successful trusted workflow attempt."""
    rid, attempt = claim['producer']
    require(all(type(n) is int and n > 0 for n in (rid, attempt)))
    path = f'actions/runs/{rid}/attempts/{attempt}'
    run = get(path)
    from .cloud_state import REPOSITORY
    require(run['id'] == rid and run['run_attempt'] == attempt and run['event'] == 'workflow_dispatch'
            and run['path'] == '.github/workflows/collection-recovery.yml'
            and run['head_branch'] == 'main' and run['head_repository']['full_name'] == REPOSITORY
            and run['head_sha'] == claim['code'] and run['conclusion'] == 'success')
    start = datetime.fromisoformat(run['run_started_at'])
    require(start.tzinfo is not None and start.astimezone(SEOUL).date() == now.astimezone(SEOUL).date())
    marker = f"Recovery {blob} {claim['delta']}"
    require(any(job['name'] == marker and job['conclusion'] == 'success' for job in get(path+'/jobs')['jobs']))
    return start


def verified_merge(store, config, now, base, blob, state):
    claim = state['claims'][blob]
    # Recompute the ceiling without double charging this reservation.
    previous = dict(state, claims={k:v for k,v in state['claims'].items() if k != blob})
    action, public, api = recovery.decision(config, previous, now, claim['origin'], blob)
    require(action == 'recover_candidates' and claim['public'] <= public and claim['api'] <= api)
    started = verify_producer(store._api, blob, claim, now)
    raw, sha = store.read('collection-recovery-' + blob)
    require(sha == claim['delta'])
    delta = json.loads(gzip.decompress(raw))
    require(started <= datetime.fromisoformat(delta['recovered_at']))
    merged = combine(base, delta, state['record'], claim, config, now)
    return dict(schema_version=1, blob=blob, delta=sha, snapshot=merged)


def merge(store, config, now, public_sha):
    """Create once. An interrupted pointer update can adopt only the exact same verified data."""
    state, lease = recovery.read_state(store._api)
    raw, blob = store.read('collection')
    require(blob == state['record']['blob'])
    claim = state['claims'][blob]
    base = parse_today(gzip.decompress(raw), now)
    expected = verified_merge(store, config, now, base, blob, state)
    kind = 'collection-merged-' + blob

    def check_versions():
        require(store.lease('collection')[0] == blob)
        require(store.lease('collection-recovery-' + blob)[0] == claim['delta'])
        require(store._api('contents/briefing.json?ref=briefing-data')['sha'] == public_sha)

    check_versions()
    try:
        saved, sha = store.read(kind)
    except ValueError as error:
        if 'http_404' not in str(error) or 'merged' in claim:
            raise
        check_versions()
        sha = store.write(kind, encode(expected), None)
    else:
        require(json.loads(gzip.decompress(saved)) == expected)
    if 'merged' in claim:
        require(claim['merged'] == sha)
        return {'status': 'already_merged'}
    check_versions()
    require(store.lease(kind)[0] == sha)
    claim.update(merged=sha, merged_at=now.isoformat(), public_sha=public_sha)
    recovery._write(store, state, lease)
    return {'status': 'collection_merged', 'recovered': len(expected['snapshot']['recovered_at'])}


def preferred(store, config, now, base, blob):
    state, _ = recovery.read_state(store._api)
    claim = state['claims'].get(blob, {})
    if 'merged' not in claim or state['record']['blob'] != blob:
        return base
    saved, sha = store.read('collection-merged-' + blob)
    require(sha == claim['merged'])
    expected = verified_merge(store, config, now, base, blob, state)
    payload = json.loads(gzip.decompress(saved))
    require(payload == expected and store.lease('collection')[0] == blob)
    return payload['snapshot']


def main():
    from pathlib import Path
    from .cloud_state import GitHubStateStore, REPOSITORY
    from .collection_snapshot import RecipientCrypto
    from .pipeline_timing import backup_origin
    from .store import load
    require(os.environ.get('GITHUB_REPOSITORY') == REPOSITORY and os.environ.get('GITHUB_ACTIONS') == 'true'
            and os.environ.get('GITHUB_EVENT_NAME') == 'workflow_dispatch'
            and os.environ.get('GITHUB_REF') == 'refs/heads/main')
    root = Path.cwd()
    store = GitHubStateStore(root, os.environ['GH_TOKEN'], RecipientCrypto(root))
    now = datetime.now(SEOUL)
    origin = backup_origin(store._api, now, None)
    require(origin is not None)
    blob = store.lease('collection')[0]
    producer = [int(os.environ[k]) for k in ('GITHUB_RUN_ID', 'GITHUB_RUN_ATTEMPT')]
    sha = upload_recovery(store, load(root/'sources.yaml', None), now, origin, blob, producer, os.environ['GITHUB_SHA'])
    if sha:
        with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
            print(f'proof={blob} {sha}', file=output)
    else:
        print('::warning::collection recovery held or no successful sources')


if __name__ == '__main__':
    main()
