"""Remembered jargon: new, explained, regloss and known; scopes; forgetting."""
from datetime import timedelta
import json
from pathlib import Path
import sys
import tempfile
import unittest
from io import StringIO
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'skills/pageguide/scripts'))
import terms


class TermsTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / 'terms.json'
        self.addCleanup(self.dir.cleanup)

    def states(self, *names, scope='repo'):
        return {r['term']: r['status'] for r in terms.check(names, scope, self.path)}

    def test_unseen_then_explained_then_known(self):
        self.assertEqual(self.states('backoff'), {'backoff': 'new'})
        terms.add('backoff', 'waiting before trying again', 'repo', self.path)
        self.assertEqual(self.states('Backoff'), {'Backoff': 'explained'})
        terms.mark_known('backoff', 'repo', self.path)
        self.assertEqual(self.states('backoff'), {'backoff': 'known'})

    def test_old_explanation_is_glossed_again_but_known_is_not(self):
        terms.add('mutex', 'a lock', 'repo', self.path)
        row = terms.load(self.path)[0]
        later = terms.now() + timedelta(days=terms.RECHECK_DAYS + 1)
        self.assertEqual(terms.status(row, later), 'regloss')
        terms.mark_known('mutex', 'repo', self.path)
        self.assertEqual(terms.status(terms.load(self.path)[0], later), 'known')

    def test_scopes_are_separate_but_global_applies_everywhere(self):
        terms.add('pipeline', 'build steps', 'one', self.path)
        self.assertEqual(self.states('pipeline', scope='two'), {'pipeline': 'new'})
        terms.add('idempotent', 'safe to repeat', 'global', self.path)
        self.assertEqual(self.states('idempotent', scope='two'), {'idempotent': 'explained'})

    def test_adding_again_updates_instead_of_duplicating(self):
        terms.add('lock', 'one', 'repo', self.path)
        terms.add('LOCK', 'two', 'repo', self.path)
        rows = terms.load(self.path)
        self.assertEqual((len(rows), rows[0]['meaning'], rows[0]['count']), (1, 'two', 2))

    def test_forget_removes_every_scope(self):
        terms.add('lock', 'x', 'a', self.path)
        terms.add('lock', 'x', 'global', self.path)
        self.assertEqual(terms.forget('lock', self.path), 2)
        self.assertEqual(self.states('lock'), {'lock': 'new'})

    def test_empty_inputs_and_damaged_file(self):
        with self.assertRaises(ValueError):
            terms.add('lock', '  ', 'repo', self.path)
        self.path.write_text('not json')
        self.assertEqual(terms.load(self.path), [])
        self.path.write_text(json.dumps({'terms': 'oops'}))
        self.assertEqual(terms.load(self.path), [])

    def test_command_line_round_trip(self):
        out = StringIO()
        with patch.object(terms, 'terms_path', return_value=self.path), \
                patch.object(terms, 'current_scope', return_value='repo'), patch('sys.stdout', out):
            self.assertEqual(terms.main(['add', 'backoff', 'wait then retry']), 0)
            self.assertEqual(terms.main(['check', 'backoff', 'jitter', '--json']), 0)
            self.assertEqual(terms.main(['list']), 0)
        text = out.getvalue()
        self.assertIn('"status": "explained"', text)
        self.assertIn('"status": "new"', text)
        self.assertIn('backoff (seen 1x): wait then retry', text)


if __name__ == '__main__':
    unittest.main()
