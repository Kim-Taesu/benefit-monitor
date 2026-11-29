"""The packed private runtime stays bounded without dropping anything a current record needs."""
from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import unittest

from benefit_monitor import runtime_retention as retention
from benefit_monitor.store import save

NOW = datetime.fromisoformat('2026-11-30T07:00:00+09:00')
OLD = (NOW - timedelta(days=8)).isoformat()
NEW = (NOW - timedelta(hours=20)).isoformat()  # KEEP_DAYS is 1 (2026-11-27)


def h(char):
    return char * 64


class RetentionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def run_dir(self, rid, at):
        save(self.root / retention.RUNS / rid / 'input.json', {'now': at})
        save(self.root / retention.RUNS / rid / 'metadata.json', {})
        return self.root / retention.RUNS / rid

    def input_file(self, sig, at):
        save(self.root / retention.INPUTS / (sig + '.json'), {'now': at})
        return self.root / retention.INPUTS / (sig + '.json')

    def document(self, name, at):
        save(self.root / retention.DOCUMENTS / name, {'retrieved_at': at})
        return self.root / retention.DOCUMENTS / name

    def test_old_unreferenced_entries_go_and_referenced_or_recent_ones_stay(self):
        stale_run, state_run, approved_run, recent_run = (self.run_dir(h(c), t) for c, t in
                                                         (('1', OLD), ('2', OLD), ('3', OLD), ('4', NEW)))
        undated_run = self.run_dir(h('5'), 'not a time')
        stale_in, state_in, approved_in, recent_in = (self.input_file(h(c), t) for c, t in
                                                     (('a', OLD), ('b', OLD), ('c', OLD), ('d', NEW)))
        stale_doc = self.document(h('e') + '-' + h('f') + '.json', OLD)
        cached_doc = self.document(h('e') + '-' + h('0') + '.json', OLD)
        recent_doc = self.document(h('9') + '-' + h('8') + '.json', NEW)
        save(self.root / 'cache/ai_review/state.json', {'items': {'x' * 24: {
            'run_id': h('2'), 'input_file': retention.INPUTS + '/' + h('b') + '.json', 'signature': h('b')}}})
        save(self.root / 'cache/ai_publish/approved.json', {'y' * 24: {'candidate_id': 'y' * 24}})
        save(self.root / 'cache/ai_publish/decisions.json', {'y' * 24: {'run_id': h('3'), 'signature': h('c')},
                                                              'z' * 24: {'run_id': h('1'), 'signature': h('a')}})
        save(self.root / 'cache/ai_review/http.json', {'hosts': {}, 'pages': {h('e'): {
            'at': (NOW - timedelta(days=1)).timestamp(), 'file': retention.DOCUMENTS + '/' + cached_doc.name}}})
        result = retention.prune(self.root, NOW)
        self.assertEqual({k: result[k] for k in ('status', 'runs', 'inputs', 'documents', 'prompts')},
                         {'status': 'pruned', 'runs': 1, 'inputs': 1, 'documents': 1, 'prompts': 0})
        self.assertFalse(stale_run.exists() or stale_in.exists() or stale_doc.exists())
        for kept in (state_run, approved_run, recent_run, undated_run, state_in, approved_in, recent_in,
                     cached_doc, recent_doc):
            self.assertTrue(kept.exists(), kept)

    def test_prompt_copies_go_from_every_run_even_referenced_and_recent_ones(self):
        # 2026-11-29: a copy of the system prompt in every stored run filled the runtime file; nothing reads it.
        kept, recent = self.run_dir(h('2'), OLD), self.run_dir(h('4'), NEW)
        for run in (kept, recent):
            (run / 'prompt.txt').write_text('system prompt')
        save(self.root / 'cache/ai_review/state.json', {'items': {'x' * 24: {'run_id': h('2')}}})
        result = retention.prune(self.root, NOW)
        self.assertEqual((result['prompts'], result['runs']), (2, 0))
        for run in (kept, recent):
            self.assertTrue((run / 'input.json').exists() and (run / 'metadata.json').exists())
            self.assertFalse((run / 'prompt.txt').exists())

    def test_verification_and_research_runs_are_kept_one_day(self):
        # 2026-11-27: research runs 1 day too (verification runs 1 day since 2026-11-25).
        old_verify = self.run_dir(h('5'), (NOW - timedelta(days=1, hours=1)).isoformat())
        save(old_verify / 'metadata.json', {'kind': 'verify'})
        new_verify = self.run_dir(h('6'), (NOW - timedelta(hours=20)).isoformat())
        save(new_verify / 'metadata.json', {'kind': 'verify'})
        research = self.run_dir(h('7'), (NOW - timedelta(hours=20)).isoformat())
        save(research / 'metadata.json', {'kind': 'research'})
        old_research = self.run_dir(h('8'), (NOW - timedelta(days=1, hours=1)).isoformat())
        save(old_research / 'metadata.json', {'kind': 'research'})
        for name in ('cache/ai_review/state.json', 'cache/ai_publish/approved.json',
                     'cache/ai_publish/decisions.json', 'cache/ai_review/http.json'):
            save(self.root / name, {})
        retention.prune(self.root, NOW)
        self.assertEqual((old_verify.exists(), new_verify.exists(), research.exists(), old_research.exists()),
                         (False, True, True, False))

    def test_unreadable_reference_file_prunes_nothing(self):
        stale = self.run_dir(h('1'), OLD)
        (self.root / 'cache/ai_publish').mkdir(parents=True)
        (self.root / 'cache/ai_publish/approved.json').write_text('{broken')
        self.assertEqual(retention.prune(self.root, NOW)['status'], 'skipped_unreadable_references')
        self.assertTrue(stale.exists())

    def test_ledger_responses_and_review_queue_are_never_touched(self):
        response = self.root / '.tools/claude-trial/live/responses' / (h('1') + '.json')
        queue = self.root / 'cache/ai_review/queue' / (h('2') + '.json')
        save(response, {'now': OLD})
        save(queue, {'now': OLD, 'observed_at': OLD})
        retention.prune(self.root, NOW)
        self.assertTrue(response.exists() and queue.exists())




class ReferencedShareTests(unittest.TestCase):
    def test_counts_stored_and_referenced_entries_only(self):
        import tempfile, json
        from pathlib import Path
        from benefit_monitor import runtime_retention as r
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ('a' * 64, 'b' * 64):
                (root / r.RUNS / name).mkdir(parents=True)
            (root / r.INPUTS).mkdir(parents=True)
            (root / r.INPUTS / ('c' * 64 + '.json')).write_text('{}')
            (root / 'cache/ai_review').mkdir(parents=True)
            (root / 'cache/ai_review/state.json').write_text(json.dumps({'items': {'x': {'run_id': 'a' * 64}}}))
            share = r.referenced_share(root)
        self.assertEqual(share['status'], 'ok')
        self.assertEqual(share['runs'], {'stored': 2, 'referenced': 1})
        self.assertEqual(share['inputs'], {'stored': 1, 'referenced': 0})
        self.assertEqual(share['documents'], {'stored': 0, 'referenced': 0})


class StaleCandidateTests(RetentionTests):
    """2026-11-29: rows not checked for STALE_DAYS stop holding their run, input and page copy."""

    def test_stale_unpublished_candidate_releases_its_run_and_input(self):
        stale_at = (NOW - timedelta(days=retention.STALE_DAYS + 1)).isoformat()
        fresh_at = (NOW - timedelta(days=retention.STALE_DAYS - 1)).isoformat()
        runs = {c: self.run_dir(h(c), OLD) for c in '567'}
        inputs = {c: self.input_file(h(c), OLD) for c in '567'}
        save(self.root / 'cache/ai_review/state.json', {'items': {
            'gone': {'run_id': h('5'), 'signature': h('5'), 'last_checked_at': stale_at},
            'live': {'run_id': h('6'), 'signature': h('6'), 'last_checked_at': fresh_at},
            'shown': {'run_id': h('7'), 'signature': h('7'), 'last_checked_at': stale_at},
            'undated': {'run_id': h('8')}}})
        save(self.root / 'cache/ai_publish/approved.json', {'shown': {}})
        save(self.root / 'cache/ai_publish/decisions.json', {'shown': {'run_id': h('7')}})
        result = retention.prune(self.root, NOW)
        self.assertEqual(result['forgotten'], {'candidates': 1, 'pages': 0, 'status': 'ok'})
        self.assertFalse(runs['5'].exists())
        self.assertFalse(inputs['5'].exists())
        self.assertTrue(runs['6'].exists() and runs['7'].exists())
        self.assertTrue(inputs['6'].exists() and inputs['7'].exists())
        from benefit_monitor.store import load
        self.assertEqual(set(load(self.root / 'cache/ai_review/state.json', {})['items']), {'live', 'shown', 'undated'})
        self.assertEqual(load(self.root / retention.LAST, {})['forgotten']['candidates'], 1)

    def test_page_index_entries_not_read_for_stale_days_release_their_copy(self):
        old_doc = self.document(h('a') + '-' + h('b') + '.json', OLD)
        new_doc = self.document(h('c') + '-' + h('d') + '.json', OLD)
        stale = (NOW - timedelta(days=retention.STALE_DAYS + 1)).timestamp()
        recent = (NOW - timedelta(days=2)).timestamp()
        save(self.root / 'cache/ai_review/http.json', {'hosts': {}, 'pages': {
            h('a'): {'at': stale, 'file': retention.DOCUMENTS + '/' + old_doc.name},
            h('c'): {'at': recent, 'file': retention.DOCUMENTS + '/' + new_doc.name}}})
        result = retention.prune(self.root, NOW)
        self.assertEqual(result['forgotten']['pages'], 1)
        self.assertFalse(old_doc.exists())
        self.assertTrue(new_doc.exists())

    def test_unreadable_approval_file_forgets_nothing(self):
        (self.root / 'cache/ai_publish').mkdir(parents=True)
        (self.root / 'cache/ai_publish/approved.json').write_text('{broken')
        stale_at = (NOW - timedelta(days=retention.STALE_DAYS + 1)).isoformat()
        save(self.root / 'cache/ai_review/state.json', {'items': {'gone': {'last_checked_at': stale_at}}})
        self.assertEqual(retention.forget_stale(self.root, NOW), {'status': 'skipped_unreadable'})
        from benefit_monitor.store import load
        self.assertIn('gone', load(self.root / 'cache/ai_review/state.json', {})['items'])


if __name__ == '__main__':
    unittest.main()
