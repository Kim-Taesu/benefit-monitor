"""Bounded private runtime: prune old AI artifacts that no current record needs.

Only three growing folders are touched: run artifacts, staged AI inputs and cached official
bodies. An entry is removed only when nothing current references it (the per-candidate review
state, the decisions behind auto-published records, the official-body cache index) and its own
recorded timestamp is older than 1 day (verification runs too). A missing or unreadable timestamp or reference file keeps
everything. The ledger (budget.json), its response cache and the review queue are never touched.

Every stored run, referenced or not, also loses its `prompt.txt` copy of the system prompt (approved 2026-11-29):
nothing reads it, `metadata.json` keeps its sha256, and the prompt itself is in the code history.
"""
from datetime import datetime, timedelta
import json
from pathlib import Path
import re
import shutil

from . import tuning
from .store import lock, save

# 14 -> 7 (2026-11-14) -> 5 (approved 2026-11-16) -> 3 (approved 2026-11-25): the encrypted runtime reached 98% of
# its 8 MiB file cap; research runs now live on in the private gate corpus (gate_corpus, ai-corpus.age).
# 3 -> 2 (approved 2026-11-25, second time): the manual refresh that day stopped at save with
# "encrypted state exceeds 8 MiB" (runtime 7.85 MiB before the run).
# 2 -> 1 (approved 2026-11-27): one day after that the runtime grew back from 7,631,716 to 8,249,985 bytes,
# above the 7.5 MiB preflight, with more candidates (district keywords, discovery search) to research.
KEEP_DAYS = tuning.value('runtime.keep_days')  # config/tuning.json
# Daily verification runs (up to 40) only feed that day's decision; their state lives in cache/ai_verify.
# 3 -> 1 (approved 2026-11-25, same change): they are the largest group of runs (37 of 56 that day).
KEEP_VERIFY_DAYS = tuning.value('runtime.keep_verify_days')
RUNS = '.tools/claude-trial/live/runs'
INPUTS = '.tools/ai-inputs'
DOCUMENTS = 'cache/ai_review/documents'
HEX = re.compile('[0-9a-f]{64}')
DOCUMENT_NAME = re.compile('[0-9a-f]{64}-[0-9a-f]{64}[.]json')


def _json(path):
    """(value, ok): a missing file is ({}, True); unreadable JSON is (None, False)."""
    try:
        return json.loads(Path(path).read_text()), True
    except FileNotFoundError:
        return {}, True
    except (OSError, ValueError):
        return None, False


def _moment(path, key):
    value, _ = _json(path)
    try:
        moment = datetime.fromisoformat(value[key])
        return moment if moment.tzinfo is not None else None
    except (KeyError, TypeError, ValueError):
        return None


def references(root):
    """(run ids, input files, document files) still referenced, or None when that cannot be told."""
    root = Path(root)
    state, state_ok = _json(root / 'cache/ai_review/state.json')
    approved, approved_ok = _json(root / 'cache/ai_publish/approved.json')
    decisions, decisions_ok = _json(root / 'cache/ai_publish/decisions.json')
    http, http_ok = _json(root / 'cache/ai_review/http.json')
    if not (state_ok and approved_ok and decisions_ok and http_ok):
        return None
    items = state.get('items', {}) if isinstance(state, dict) else None
    pages = http.get('pages', {}) if isinstance(http, dict) else None
    if not all(isinstance(v, dict) for v in (items, approved, decisions, pages)):
        return None
    runs, inputs, documents = set(), set(), set()
    for row in items.values():
        if isinstance(row, dict):
            runs.add(row.get('run_id'))
            inputs.add(row.get('input_file'))
            if isinstance(row.get('signature'), str):
                inputs.add(INPUTS + '/' + row['signature'] + '.json')
    for cid in approved:
        row = decisions.get(cid)
        if isinstance(row, dict):
            runs.add(row.get('run_id'))
            if isinstance(row.get('signature'), str):
                inputs.add(INPUTS + '/' + row['signature'] + '.json')
    for row in pages.values():
        if isinstance(row, dict):
            documents.add(row.get('file'))
    return runs, inputs, documents


# Approved 2026-11-29: the review state never dropped a candidate, so every candidate ever researched kept its
# last run and input referenced (281 of 383 runs, 311 of 458 inputs) and the official-page index kept every URL
# ever read (609 of 613 documents), and the runtime grew back to 94% of its cap whatever KEEP_DAYS was.
STALE_DAYS = tuning.value('runtime.stale_candidate_days')
LAST = '.tools/cloud-state/retention.json'


def forget_stale(root, now):
    """Drop review-state rows not checked for STALE_DAYS (unless auto-published) and page-index entries not read
    for STALE_DAYS, so prune() can remove what only they referenced. A candidate that comes back is researched
    again from the start. Unreadable files, rows without a timestamp and the review queue are left as they are."""
    root = Path(root)
    cutoff = now - timedelta(days=STALE_DAYS)
    out = {'candidates': 0, 'pages': 0}
    with lock(root / 'cache/ai_review/.lock'):
        state, state_ok = _json(root / 'cache/ai_review/state.json')
        approved, approved_ok = _json(root / 'cache/ai_publish/approved.json')
        http, http_ok = _json(root / 'cache/ai_review/http.json')
        if not (state_ok and approved_ok and http_ok and isinstance(approved, dict)):
            return {'status': 'skipped_unreadable'}
        items = state.get('items') if isinstance(state, dict) else None
        if isinstance(items, dict):
            for cid in [c for c, row in items.items() if c not in approved and _older(row, cutoff)]:
                del items[cid]
                out['candidates'] += 1
            if out['candidates']:
                save(root / 'cache/ai_review/state.json', state)
        pages = http.get('pages') if isinstance(http, dict) else None
        if isinstance(pages, dict):
            limit = cutoff.timestamp()
            for key in [k for k, row in pages.items()
                        if isinstance(row, dict) and isinstance(row.get('at'), (int, float)) and row['at'] < limit]:
                del pages[key]
                out['pages'] += 1
            if out['pages']:
                save(root / 'cache/ai_review/http.json', http)
    return dict(out, status='ok')


def _older(row, cutoff):
    try:
        moment = datetime.fromisoformat(row['last_checked_at'])
    except (KeyError, TypeError, ValueError):
        return False
    return moment.tzinfo is not None and moment < cutoff


def prune(root, now):
    """Remove unreferenced entries older than KEEP_DAYS; returns the counts removed (or skipped)."""
    if now.tzinfo is None:
        raise ValueError('timezone required')
    root = Path(root)
    forgotten = forget_stale(root, now)
    refs = references(root)
    if refs is None:
        return {'status': 'skipped_unreadable_references', 'forgotten': forgotten}
    runs, inputs, documents = refs
    cutoff = now - timedelta(days=KEEP_DAYS)
    removed = {'runs': 0, 'inputs': 0, 'documents': 0, 'prompts': 0}

    def old(path, key):
        moment = _moment(path, key)
        return moment is not None and moment < cutoff

    verify_cutoff = now - timedelta(days=KEEP_VERIFY_DAYS)
    folder = root / RUNS
    for path in sorted(folder.iterdir()) if folder.is_dir() else ():
        if path.is_symlink() or not path.is_dir() or not HEX.fullmatch(path.name):
            continue
        prompt = path / 'prompt.txt'
        if prompt.is_file() and not prompt.is_symlink():
            prompt.unlink()
            removed['prompts'] += 1
        if path.name in runs:
            continue
        kind, _ = _json(path / 'metadata.json')
        moment = _moment(path / 'input.json', 'now')
        limit = verify_cutoff if isinstance(kind, dict) and kind.get('kind') == 'verify' else cutoff
        if moment is None or moment >= limit:
            continue
        shutil.rmtree(path)
        removed['runs'] += 1
    for relative, pattern, key, keep, count in ((INPUTS, HEX, 'now', inputs, 'inputs'),
                                                (DOCUMENTS, DOCUMENT_NAME, 'retrieved_at', documents, 'documents')):
        folder = root / relative
        for path in sorted(folder.iterdir()) if folder.is_dir() else ():
            name = path.name if pattern is DOCUMENT_NAME else path.name.removesuffix('.json')
            if (path.is_symlink() or not path.is_file() or not path.name.endswith('.json') or not pattern.fullmatch(name)
                    or relative + '/' + path.name in keep or not old(path, key)):
                continue
            path.unlink()
            removed[count] += 1
    result = dict(removed, status='pruned', forgotten=forgotten)
    save(root / LAST, {'at': now.isoformat(), **result})  # read by the day's runtime report (not packed)
    return result


def referenced_share(root):
    """How many stored runs, inputs and documents the current records still reference (counts only)."""
    refs = references(root)
    if refs is None:
        return {'status': 'unreadable_references'}
    out = {'status': 'ok'}
    for (relative, keep, count) in ((RUNS, refs[0], 'runs'), (INPUTS, refs[1], 'inputs'), (DOCUMENTS, refs[2], 'documents')):
        folder = Path(root) / relative
        names = [p for p in folder.iterdir()] if folder.is_dir() else []
        if count == 'runs':
            held = sum(p.name in keep for p in names if p.is_dir())
        else:
            held = sum(relative + '/' + p.name in keep for p in names if p.is_file())
        out[count] = {'stored': len(names), 'referenced': held}
    return out
