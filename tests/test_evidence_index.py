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
    NONE = staticmethod(lambda: None)

    def name(self, env, near=None):
        return index.agent_name(env, ancestor=lambda: near)

    def test_explicit_name_wins_then_known_agents(self):
        self.assertEqual(self.name({'PAGEGUIDE_AGENT': 'reviewer', 'CLAUDECODE': '1'}), 'reviewer')
        self.assertEqual(self.name({'CLAUDECODE': '1'}), 'claude')
        self.assertEqual(self.name({'CODEX_THREAD_ID': 'x'}), 'codex')
        self.assertEqual(self.name({'AI_AGENT': 'pi', 'PI_CODING_AGENT': 'true'}), 'pi')
        self.assertEqual(self.name({'AI_AGENT': 'claude-code_2-1-310_agent'}), 'claude')
        self.assertEqual(self.name({'AI_AGENT': 'aider'}), 'aider')
        self.assertEqual(self.name({}), 'unknown')

    def test_real_variables_seen_from_codex_and_pi_started_inside_claude(self):
        claude = {'AI_AGENT': 'claude-code_2-1-310_agent', 'CLAUDE_CODE_SESSION_ID': 'bc8dfcbb-657',
                  'CLAUDECODE': '1'}
        codex = dict(claude, CODEX_THREAD_ID='01a17957-fab', CODEX_SANDBOX='seatbelt')
        pi = dict(claude, AI_AGENT='pi', PI_CODING_AGENT='true', PI_SESSION_ID='01a17957-fa2')
        self.assertEqual(index.env_agents(codex), ['codex', 'claude'])
        self.assertEqual(self.name(codex, near='codex'), 'codex')
        self.assertEqual(self.name(pi, near='pi'), 'pi')
        self.assertEqual(index.session_id(codex, 'codex'), '01a17957')
        self.assertEqual(index.session_id(pi, 'pi'), '01a17957')

    def test_the_nearest_agent_process_breaks_a_tie_either_way(self):
        both = {'CLAUDECODE': '1', 'CODEX_THREAD_ID': 'x'}
        self.assertEqual(self.name(both, near='claude'), 'claude')  # Claude started inside Codex
        self.assertEqual(self.name(both, near='codex'), 'codex')
        self.assertEqual(self.name(both, near=None), 'codex')       # unsure: the more specific one

    def test_command_lines_are_matched_to_agents(self):
        for command, name in [('claude --resume', 'claude'), ('/Users/x/.local/bin/pi ', 'pi'),
                              ('node /usr/lib/codex/bin/codex exec foo', 'codex'), ('/bin/sh ./pi', 'pi'),
                              ('/usr/bin/python3 pageguide.py', None), ('vim pi.txt', None), ('', None)]:
            self.assertEqual(index.command_agent(command), name, command)

    def test_the_agent_process_id_is_recorded_when_it_matches(self):
        with patch.object(index, 'ancestor_agent_process', return_value=('codex', 4321)):
            self.assertEqual(index.origin(env={'PAGEGUIDE_AGENT': 'codex'}).get('agent_pid'), 4321)
            self.assertNotIn('agent_pid', index.origin(env={'PAGEGUIDE_AGENT': 'pi'}))  # another agent's pid

    def test_ancestor_walk_finds_the_agent_process(self):
        chain = {'100': '90 /usr/bin/python3 pageguide.py', '90': '80 /bin/zsh -c x', '80': '70 codex exec foo',
                 '70': '1 -zsh'}

        def fake(cmd, **kw):
            from types import SimpleNamespace
            return SimpleNamespace(stdout=chain.get(cmd[-1], ''))
        with patch('subprocess.run', fake), patch('os.getpid', return_value=100), \
             patch.object(index, 'libproc_info', return_value=None), \
             patch.object(index, 'proc_info', return_value=None):  # force the ps fallback
            self.assertEqual(index.ancestor_agent(), 'codex')
        with patch('subprocess.run', fake), patch('os.getpid', return_value=70), \
             patch.object(index, 'libproc_info', return_value=None), \
             patch.object(index, 'proc_info', return_value=None):
            self.assertIsNone(index.ancestor_agent())

    def test_libproc_is_tried_first_so_it_works_where_ps_is_blocked(self):
        tree = {10: (9, None), 9: (8, None), 8: (7, 'codex'), 7: (1, None)}  # a sandboxed codex command
        with patch.object(index, 'libproc_info', side_effect=tree.get), \
             patch.object(index, 'ps_info', return_value=None), patch('os.getpid', return_value=10):
            self.assertEqual(index.ancestor_agent_process(), ('codex', 8))

    def test_ps_is_the_fallback_when_libproc_finds_no_agent(self):
        with patch.object(index, 'libproc_info', return_value=(1, None)), \
             patch.object(index, 'ps_info', side_effect={10: (9, None), 9: (1, 'pi')}.get), \
             patch('os.getpid', return_value=10), patch.object(index, 'proc_info', return_value=None):
            self.assertEqual(index.ancestor_agent_process(), ('pi', 9))

    def test_linux_proc_avoids_ps_for_a_readable_process_chain(self):
        tree = {10: (9, None), 9: (8, None), 8: (1, 'pi')}
        with patch.object(index, 'libproc_info', return_value=None), \
                patch.object(index, 'proc_info', side_effect=tree.get), patch.object(index, 'ps_info') as ps:
            self.assertEqual(index.ancestor_agent_process(pid=10), ('pi', 8))
        ps.assert_not_called()

    @unittest.skipUnless(sys.platform.startswith('linux'), '/proc is Linux only')
    def test_proc_stat_command_can_contain_spaces_and_parentheses(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / '123'
            root.mkdir()
            (root / 'stat').write_text('123 (odd ) command) S 42 0 0 0')
            (root / 'cmdline').write_bytes(b'node\0/usr/bin/pi\0--print\0')
            self.assertEqual(index.proc_info(123, temp), (42, 'pi'))
            self.assertIsNone(index.proc_info(456, temp))

    def test_the_walk_stops_at_init_and_on_missing_processes(self):
        self.assertEqual(index.walk_agents(lambda pid: (1, None), 5, 12), (None, None))
        self.assertEqual(index.walk_agents(lambda pid: None, 5, 12), (None, None))
        loop = {5: (6, None), 6: (5, None)}
        self.assertEqual(index.walk_agents(loop.get, 5, 12), (None, None))  # a loop cannot hang it

    @unittest.skipUnless(sys.platform == 'darwin', 'libproc is macOS only')
    def test_libproc_reads_a_real_process(self):
        found = index.libproc_info(os.getpid())
        self.assertIsNotNone(found)
        self.assertEqual(found[0], os.getppid())

    def test_session_is_shortened(self):
        self.assertEqual(index.session_id({'CLAUDE_CODE_SESSION_ID': 'abcdef1234567890'}, 'claude'), 'abcdef12')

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

    def test_batch_provenance_is_collected_once_and_not_reused_afterward(self):
        with patch.object(index, 'origin', side_effect=[{'agent':'pi','label':'batch'}, {'agent':'codex','label':'next'}]) as origin:
            with index.batch_origin(self.root):
                self.save()
                self.save()
            self.assertEqual(origin.call_count, 1)
            self.save()
            self.assertEqual(origin.call_count, 2)
        self.assertEqual([e['origin']['label'] for e in index.entries()], ['next','batch','batch'])

    def test_cancelled_batch_restores_provenance_context(self):
        with patch.object(index, 'origin', side_effect=[{'agent':'pi'}, {'agent':'codex'}]) as origin:
            with self.assertRaises(KeyboardInterrupt):
                with index.batch_origin(self.root):
                    raise KeyboardInterrupt
            self.save()
            self.assertEqual(origin.call_count, 2)
        self.assertEqual(index.entries()[0]['origin']['agent'], 'codex')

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


class ShortLinkTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        patcher = patch.dict(os.environ, XDG_STATE_HOME=self.temp.name)
        patcher.start()
        self.addCleanup(patcher.stop)
        source = Path(self.temp.name) / 'a.py'
        source.write_text('def f():\n    return 1\n')
        notes = Path(self.temp.name) / 'n.json'
        notes.write_text(json.dumps([dict(start_line=2, end_line=2, label='One', note='n', quote='return 1',
                                          kind='evidence')]))
        self.doc = pg.make_document(str(source), str(notes))

    def test_new_links_are_short_and_still_load(self):
        url = integration.save_snapshot(self.doc)[0]['url']
        ident = url.split('/')[-2]
        self.assertEqual(len(ident), 16)
        self.assertLess(len(url), 60)
        loaded, index = integration.load_snapshot(url)
        self.assertEqual(index, 0)
        self.assertEqual(len(integration.parse_url(url)[0]), 32)   # resolved to the stored file
        full = integration.parse_url(url)[0]
        self.assertEqual(integration.load_snapshot(url.replace(ident, full))[1], 0)  # old long form too

    def test_a_missing_snapshot_is_reported_when_loaded_not_when_parsed(self):
        url = 'https://pageguide.invalid/evidence/' + 'ab' * 8 + '/1'
        self.assertEqual(integration.parse_url(url), ('ab' * 8, 0))
        with self.assertRaises(ValueError):
            integration.load_snapshot(url)

    def test_two_snapshots_never_share_a_short_id(self):
        with patch('uuid.uuid4') as fake:
            from types import SimpleNamespace
            fake.side_effect = [SimpleNamespace(hex='a' * 32), SimpleNamespace(hex='a' * 16 + 'b' * 16),
                                SimpleNamespace(hex='c' * 32)]
            first = integration.save_snapshot(self.doc)[0]['url']
            second = integration.save_snapshot(self.doc)[0]['url']
        self.assertNotEqual(first.split('/')[-2], second.split('/')[-2])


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
