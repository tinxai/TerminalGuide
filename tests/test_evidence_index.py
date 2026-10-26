"""Which agent made each citation, and the inbox that lists them."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'skills/pageguide/scripts'))
import evidence_index as index
import herdr_integration as integration
import open_viewer
import pageguide as pg


class AgentDetectionTests(unittest.TestCase):
    def test_explicit_name_wins_then_known_agents(self):
        self.assertEqual(index.agent_name({'PAGEGUIDE_AGENT': 'reviewer', 'CLAUDECODE': '1'}), 'reviewer')
        self.assertEqual(index.agent_name({'CLAUDECODE': '1'}), 'claude')
        self.assertEqual(index.agent_name({'CODEX_HOME': '/x'}), 'codex')
        self.assertEqual(index.agent_name({'AI_AGENT': 'pi/1.2'}), 'pi')
        self.assertEqual(index.agent_name({}), 'unknown')

    def test_session_is_shortened(self):
        self.assertEqual(index.session_id({'CLAUDE_CODE_SESSION_ID': 'abcdef1234567890'}), 'abcdef12')

    def test_describe_and_ago_and_since(self):
        o = dict(agent='codex', label='retry-fix', repo='app', branch='retry-fix')
        self.assertEqual(index.describe(o), 'codex · retry-fix · app@retry-fix')
        now = datetime.now(timezone.utc)
        self.assertEqual(index.ago((now - timedelta(minutes=5)).isoformat(), now), '5m ago')
        self.assertLess(index.parse_since('2h'), now - timedelta(hours=1, minutes=59))
        with self.assertRaises(ValueError):
            index.parse_since('soon')


class IndexTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        patcher = patch.dict(os.environ, XDG_STATE_HOME=str(self.root / 'state'))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.source = self.root / 'a.py'
        self.source.write_text('def f():\n    return 1\n')
        notes = self.root / 'n.json'
        notes.write_text(json.dumps([dict(start_line=2, end_line=2, label='Returns one',
                                          note='f returns 1.', quote='return 1', kind='evidence')]))
        self.doc = pg.make_document(str(self.source), str(notes))

    def save(self, **env):
        with patch.dict(os.environ, env):
            return integration.save_snapshot(self.doc)

    def test_save_records_who_made_it(self):
        urls = self.save(PAGEGUIDE_AGENT='codex', PAGEGUIDE_LABEL='retry-fix')
        found = index.entries()
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]['origin']['agent'], 'codex')
        self.assertEqual(found[0]['origin']['label'], 'retry-fix')
        self.assertEqual(found[0]['citations'][0]['url'], urls[0]['url'])
        identifier = integration.parse_url(urls[0]['url'])[0]
        self.assertEqual(index.lookup(identifier)['agent'], 'codex')

    def test_filters_and_newest_first(self):
        self.save(PAGEGUIDE_AGENT='claude')
        newest = self.save(PAGEGUIDE_AGENT='codex')
        self.assertEqual([e['origin']['agent'] for e in index.entries()], ['codex', 'claude'])
        self.assertEqual(len(index.entries(agent='claude')), 1)
        self.assertEqual(index.entries(label='nope'), [])
        future = datetime.now(timezone.utc) + timedelta(hours=1)
        self.assertEqual(index.entries(since=future), [])
        self.assertEqual(index.entries()[0]['citations'][0]['url'], newest[0]['url'])

    def test_a_broken_index_never_blocks_saving(self):
        (self.root / 'state/pageguide').mkdir(parents=True)
        (self.root / 'state/pageguide/evidence').mkdir(parents=True)
        (self.root / 'state/pageguide/evidence/index.jsonl').mkdir()  # unwritable as a file
        self.assertEqual(len(self.save()), 1)

    def test_corrupt_lines_are_skipped(self):
        self.save(PAGEGUIDE_AGENT='claude')
        with index.index_path().open('a') as stream:
            stream.write('not json\n{"time":"bad"}\n')
        self.assertEqual(len(index.entries()), 1)

    def test_inbox_prints_and_json(self):
        self.save(PAGEGUIDE_AGENT='claude')
        from io import StringIO
        with patch('sys.stdout', new=StringIO()) as out:
            self.assertEqual(index.main([]), 0)
        self.assertIn('claude', out.getvalue())
        self.assertIn('Returns one', out.getvalue())
        with patch('sys.stdout', new=StringIO()) as out:
            index.main(['--json', '--agent', 'claude'])
        self.assertEqual(json.loads(out.getvalue())[0]['origin']['agent'], 'claude')

    def test_watch_marks_new_entries_and_stops_on_interrupt(self):
        import argparse
        self.save(PAGEGUIDE_AGENT='claude')
        args = argparse.Namespace(agent=None, repo=None, branch=None, label=None, limit=20, watch=2.0)
        rounds = []

        def sleep(_):
            if not rounds:
                self.save(PAGEGUIDE_AGENT='codex')  # lands between refreshes
            rounds.append(1)
            if len(rounds) == 2:
                raise KeyboardInterrupt

        from io import StringIO
        with patch('sys.stdout', new=StringIO()) as out:
            self.assertEqual(index.watch(args, None, sleep=sleep), 0)
        text = out.getvalue()
        self.assertIn('1 new', text)
        self.assertIn('* codex', text)
        self.assertNotIn('* claude', text)

    def test_open_latest_picks_the_newest_matching_link(self):
        self.save(PAGEGUIDE_AGENT='claude')
        newest = self.save(PAGEGUIDE_AGENT='codex')
        with patch('setup_env.reexec_in_venv'), patch('herdr_integration.main') as show:
            open_viewer.main(['--latest'])
            self.assertEqual(show.call_args[0][0][1], newest[0]['url'])
            open_viewer.main(['--latest', '--agent', 'claude'])
            self.assertNotEqual(show.call_args[0][0][1], newest[0]['url'])
        with patch('sys.stderr'):
            self.assertEqual(open_viewer.main(['--latest', '--agent', 'ghost']), 2)


class GitInfoTests(unittest.TestCase):
    def test_worktrees_report_the_main_repo_name_and_their_branch(self):
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp).resolve() / 'app'
            repo.mkdir()
            run = lambda *a, cwd=repo: subprocess.run(['git', '-c', 'user.email=a@b', '-c', 'user.name=t', *a],
                                                      cwd=cwd, check=True, capture_output=True)
            run('init', '-q', '-b', 'main')
            (repo / 'x').write_text('x')
            run('add', '.')
            run('commit', '-qm', 'init')
            run('worktree', 'add', '-q', '../wt', '-b', 'feature')
            info = index.git_info(Path(temp).resolve() / 'wt')
            self.assertEqual((info['repo'], info['branch']), ('app', 'feature'))
            self.assertEqual(index.git_info(temp), {})


if __name__ == '__main__':
    unittest.main()
