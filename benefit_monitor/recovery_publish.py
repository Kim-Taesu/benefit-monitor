"""Revalidate an approved public export after private collection recovery. Never publish candidates."""
from copy import deepcopy
from datetime import datetime
import gzip
import json
import os
from pathlib import Path
import re
import subprocess

from . import auto_release, collection_merge, collection_recovery, cost_policy, live_check, operations
from . import public_snapshot, publish
from .auto_publish import takedown_matches
from .briefing import SEOUL, aware_time, identity
from .cloud_state import REPOSITORY, _blob_sha
from .store import load


def require(test, reason):
    if not test:
        raise ValueError('recovery publication stopped: ' + reason)


def preserve(before, after, now, auto):
    old = {identity(row): row for row in before['items']}
    kept = {identity(row): row for row in after['items']}
    require(len(old) == len(before['items']) and len(kept) == len(after['items']), 'duplicate')
    require(kept.keys() <= old.keys(), 'new candidate')
    require(aware_time(after['valid_through']) <= aware_time(before['valid_through']), 'later cutoff')
    for key, row in old.items():
        if key in kept:
            require(kept[key] == row, 'changed fact or cutoff')
            continue
        if aware_time(row['display_until']) <= now:
            continue
        if auto_release.is_auto(row):
            approved, takedowns = auto
            review = row['review']
            record = approved.get(review['candidate_id'], {})
            if record.get('status') == 'withdrawn' or takedown_matches(review, takedowns):
                continue
        raise ValueError('unexplained loss of approved item')


def rebuild(root, before, observations, now, auto):
    """The report time is the latest actual observation, never a retry or publication time."""
    data = deepcopy(before)
    require(data['status'] == 'partial' and observations and data['coverage_incomplete'] is True, 'invalid basis')
    require(aware_time(data['source_report_at']).date() == now.date() == aware_time(data['generated_at']).date(),
            'different day')
    rows = {row['source']: row for row in data['coverage']['sources']}
    require(len(rows) == len(data['coverage']['sources']), 'duplicate source')
    state = data['operational_state']
    for source, stamp in observations.items():
        at = aware_time(stamp)
        require(source in collection_recovery.ELIGIBLE and rows[source]['status'] == 'failed', 'not failed')
        previous = state['sources'].get(source, {}).get('last_attempt_at')
        require(at.date() == now.date() and at <= now and (not previous or aware_time(previous) < at), 'stale recovery')
        operations.health(state, [source], [], at)
        rows[source]['status'] = 'checked'
    observed = max(aware_time(t) for t in observations.values())
    require(observed >= aware_time(before['source_report_at']), 'newer public report')
    data.update(generated_at=now.isoformat(), source_report_at=observed.isoformat())
    clean = public_snapshot.validate(root, data, now, auto)
    preserve(before, clean, now, auto)
    require(clean['status'] == 'partial' and clean['coverage_incomplete'], 'empty or complete')
    require({r['source']: r['status'] for r in clean['coverage']['sources']} ==
            {key: row['status'] for key, row in rows.items()}, 'coverage changed')
    return clean


def check_details(root, data, observations, now, auto, budget):
    """Only previously published items from recovered sources. Checks never renew approvals."""
    from .official_reader import OfficialReader
    from .validation import validate
    config = load(root/'sources.yaml', None)
    sources = {s['id']: s for s in config['sources']}
    approved, takedowns = auto
    facts = publish.releases(root, config, now)
    human, selected = [], {}
    for row in data['items']:
        if row['source'] not in observations:
            continue
        if auto_release.is_auto(row):
            cid = row['review']['candidate_id']
            selected[cid] = deepcopy(approved[cid])
        else:
            human.append(validate(facts[identity(row)], sources, now))
    require(not auto_release.rule_withdrawals(selected, now), 'existing hold rule')
    due = auto_release.recheck_targets(selected, takedowns, sources, now)
    require(len(selected) <= auto_release.MAX_RECHECKS, 'too many checks')
    require(not any(selected[c]['source'] == 'eshare' for c in due), 'unknown API allowance')
    if not human and not due:
        return
    require(type(budget) is int and 0 < budget <= 95, 'no reserved checks')
    state = deepcopy(data['operational_state'])
    prior = cost_policy.budget
    try:
        cost_policy.reset(budget)
        errors = operations.check_bodies(state, human, sources, now, len(human),
                                         selected, takedowns, OfficialReader(root, now))
        require(not errors, 'detail failure')
        for item in human:
            row = state['items'][item.id]
            require(row.get('body_checked_at') == now.isoformat() and row.get('body_comparison') == 'same',
                    'human detail not confirmed')
        for cid in due:
            require(selected[cid].get('status') != 'withdrawn'
                    and selected[cid]['review']['checked_at'] == now.isoformat(), 'auto detail not confirmed')
    finally:
        cost_policy.budget = prior


def content(data):
    return (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+'\n').encode()


def current_auto(ref='briefing-data'):
    approved = public_snapshot._contents('ai-approved.json', ref)
    removed = public_snapshot._contents('ai-takedowns.json', ref)
    if removed is None:
        # A new repository can have no takedown file yet. Deletion must never lift a hold.
        history = subprocess.run(['gh', 'api', '--hostname', 'github.com',
            f'repos/{REPOSITORY}/commits?sha={ref}&path=ai-takedowns.json&per_page=1'],
            check=True, capture_output=True, text=True)
        require(json.loads(history.stdout) == [], 'takedown history disappeared')
        removed = []
    require(isinstance(approved, dict) and isinstance(removed, list)
            and all(isinstance(t, dict) for t in removed), 'missing approval or takedown file')
    return approved, removed


def check_public(root, data, now, auto):
    clean = public_snapshot.validate(root, data, now, auto)
    require(clean['items'] == data['items'] and clean['source_health'] == data['source_health']
            and clean['coverage'] == data['coverage'] and clean['status'] == 'partial'
            and clean['coverage_incomplete'] is True, 'approval, expiration or coverage changed')
    require(not live_check.check(clean, before=data, now=now).failures, 'live checks failed')
    return clean


def deliver(root, store, now, public_sha, producer=None):
    from .cloud_daily import actions_request, mirror, runner_environment

    state, lease = collection_recovery.read_state(store._api)
    blob = state['record']['blob']
    claim = state['claims'][blob]
    if producer is not None:
        require(claim['producer'] == producer, 'different recovery run')
    require(store.lease('collection')[0] == blob and claim.get('merged'), 'missing merge')
    code = os.environ['GITHUB_SHA']
    require(re.fullmatch('[a-f0-9]{40}', code) and code == claim['code'], 'code changed')
    require(os.environ.get('GITHUB_REF') == 'refs/heads/main', 'non-main delivery')
    config = load(root/'sources.yaml', None)
    raw, version = store.read('collection')
    require(version == blob, 'source changed')
    base = json.loads(gzip.decompress(raw))
    merged = collection_merge.preferred(store, config, now, base, blob)
    observations = merged['recovered_at']
    public = public_snapshot._contents('briefing.json', 'briefing-data')
    auto = current_auto()
    progress = claim.get('publication')
    if progress is None:
        require(public_sha == claim['public_sha'], 'newer public export')
        clean = rebuild(root, public, observations, now, auto)
        check_public(root, clean, now, auto)
        require(not live_check.check(clean, before=public, now=now).failures, 'lost public section')
        delta, delta_sha = store.read('collection-recovery-' + blob)
        require(delta_sha == claim['delta'], 'recovery changed')
        # Reuse the unspent part of this worker's existing reservation, at most once.
        remaining = claim['public'] - json.loads(gzip.decompress(delta))['public_used']
        progress = claim['publication'] = dict(status='checking')
        collection_recovery._write(store, state, lease)
        state, lease = collection_recovery.read_state(store._api)
        require(state['record']['blob'] == blob and state['claims'][blob]['publication'] == progress,
                'reservation changed')
        progress = state['claims'][blob]['publication']
        check_details(root, clean, observations, now, auto, remaining)
        require(current_auto() == auto and store.lease('collection')[0] == blob
                and store.lease('collection-merged-' + blob)[0] == claim['merged'], 'inputs changed')
        payload = content(clean)
        commit = mirror(root, REPOSITORY, env=runner_environment(store), content=payload, expected_sha=public_sha)
        require(re.fullmatch('[a-f0-9]{40}', commit), 'invalid commit')
        progress.update(status='staged', commit=commit, sha=_blob_sha(payload))
        collection_recovery._write(store, state, lease)
    else:
        require(progress['status'] == 'staged' and public_sha == progress['sha'], 'unconfirmed or stale stage')
        check_public(root, public, now, auto)
    commit = progress['commit']
    require(store._api('contents/briefing.json?ref=briefing-data')['sha'] == progress['sha']
            and store.lease('collection')[0] == blob and current_auto(commit) == current_auto() == auto,
            'publication conflict')
    actions_request(store, 'actions/workflows/briefing-pages.yml/dispatches', body={'ref':'main', 'inputs':{
        'deploy_approved_snapshot':'true', 'snapshot_commit':commit, 'expected_code_sha':code,
        'recovery_origin':blob}})
    return dict(status='dispatched_not_yet_verified', snapshot_commit=commit)


def guard(root, now, blob, commit):
    """Run on the publishing runner, again immediately before deployment."""
    from scripts.cloudflare_release import blob_sha
    require(all(re.fullmatch('[a-f0-9]{40}', s) for s in (blob, commit)), 'invalid revision')
    state = public_snapshot._contents('collection-recovery.json', 'briefing-data')
    claim = state['claims'][blob]
    progress = claim['publication']
    require(state['record']['blob'] == blob == blob_sha(REPOSITORY, 'ai-collection.age')
            and claim['merged'] == blob_sha(REPOSITORY, 'ai-collection-merged-'+blob+'.age')
            and progress['status'] == 'staged' and progress['commit'] == commit
            and progress['sha'] == blob_sha(REPOSITORY, 'briefing.json', commit) == blob_sha(REPOSITORY, 'briefing.json'),
            'changed publication')
    auto = current_auto()
    require(auto == current_auto(commit), 'approvals or takedowns changed')
    data = public_snapshot._contents('briefing.json', commit)
    return check_public(root, data, now, auto)


def verify_live(expected, actual, now):
    require(not live_check.check(actual, before=expected, now=now).failures, 'live checks failed')
    for key in ('generated_at', 'source_report_at', 'items', 'status', 'coverage_incomplete', 'coverage', 'source_health'):
        require(actual[key] == expected[key], 'live mismatch: '+key)
    require(actual['valid_through'] == expected['valid_through'], 'changed validity')
    require(actual['coverage_incomplete'] is True and actual['status'] == 'partial'
            and aware_time(actual['valid_through']) > now
            and all(aware_time(row['display_until']) > now for row in actual['items']), 'expired or incomplete')


def main():
    import sys
    from scripts.cloudflare_release import DELIVERY, fetch
    root = Path.cwd()
    now = datetime.now(SEOUL)
    expected = guard(root, now, os.environ['RECOVERY_ORIGIN'], os.environ['SNAPSHOT_COMMIT'])
    if sys.argv[1:] == ['verify']:
        staged = load(root/DELIVERY/'benefit-monitor/briefing.json', None)
        verify_live(expected, staged, now)
        verify_live(staged, json.loads(fetch('briefing.json')), now)
        print('Recovery release verified')


if __name__ == '__main__':
    main()
