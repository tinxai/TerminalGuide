"""Dashboard rows, seen state, overlap warnings and the plain frame."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from io import StringIO
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'skills/pageguide/scripts'))
import dashboard


def entry(identifier, agent, label='', worktree='/w/a', time='2026-10-26T10:00:00+00:00', labels=('Tests pass',)):
    return dict(id=identifier, time=time, kind='source', title='t',
                origin=dict(agent=agent, label=label, worktree=worktree, repo='app', branch=label or 'main'),
                citations=[dict(number=i + 1, label=l, url=f'https://pageguide.invalid/evidence/{identifier}/{i + 1}')
                           for i, l in enumerate(labels)])


class RowTests(unittest.TestCase):
    def test_groups_by_agent_and_worktree_newest_first(self):
        found = [entry('3', 'codex', 'retry', '/w/b', '2026-10-26T11:00:00+00:00'),
                 entry('2', 'claude', 'auth', '/w/a', '2026-10-26T10:30:00+00:00'),
                 entry('1', 'claude', 'auth', '/w/a')]
        rows = dashboard.build_rows(found, seen={'1'})
        self.assertEqual([dashboard.row_name(r) for r in rows], ['codex · retry', 'claude · auth'])
        auth = rows[1]
        self.assertEqual((auth['new'], len(auth['entries']), len(auth['citations'])), (1, 2, 2))
        self.assertEqual(auth['unseen'], {'2'})

    def test_mark_row_and_seen_file_round_trip(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, XDG_STATE_HOME=temp):
            rows = dashboard.build_rows([entry('1', 'claude'), entry('2', 'claude')], set())
            seen = set()
            dashboard.mark_row(rows[0], seen, True)
            dashboard.save_seen(seen)
            self.assertEqual(dashboard.load_seen(), {'1', '2'})
            dashboard.mark_row(rows[0], seen, False)
            self.assertEqual(seen, set())
            self.assertEqual(oct(dashboard.state_path().stat().st_mode & 0o777), '0o600')

    def test_a_corrupt_state_file_means_nothing_seen(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, XDG_STATE_HOME=temp):
            path = dashboard.state_path()
            path.parent.mkdir(parents=True)
            path.write_text('{nope')
            self.assertEqual(dashboard.load_seen(), set())


class RenderTests(unittest.TestCase):
    def frame(self, rows, risks=None, selected=0, focus='rows', cite=0, width=100, height=24):
        return dashboard.render(rows, selected, focus, cite, risks or {}, width, height)

    def test_empty_and_normal_frames_fit_the_screen(self):
        self.assertIn('No evidence yet', ' '.join(t for t, _ in self.frame([])))
        rows = dashboard.build_rows([entry('1', 'claude', 'auth')], set())
        lines = self.frame(rows, height=20)
        self.assertEqual(len(lines), 20)
        self.assertTrue(all(len(t) <= 100 for t, _ in lines))
        self.assertIn('1 new', lines[2][0])
        self.assertEqual(lines[2][1], 'sel')

    def test_overlap_warning_shows_on_the_row_and_below(self):
        rows = dashboard.build_rows([entry('1', 'claude', 'auth', '/w/a'), entry('2', 'codex', 'retry', '/w/b')], set())
        text = '\n'.join(t for t, _ in self.frame(rows, risks={'/w/a': [('retry', ['api.py'])]}))
        self.assertIn('⚠ overlaps retry', text)
        self.assertIn('Same lines as retry: api.py', text)

    def test_status_stays_visible_on_a_narrow_screen(self):
        rows = dashboard.build_rows([entry('1', 'claude', 'auth-refactor')], set())
        self.assertIn('1 new', self.frame(rows, width=40)[2][0])

    def test_many_rows_scroll_and_keep_the_selection_in_view(self):
        rows = dashboard.build_rows([entry(str(i), 'claude', f'task{i}', f'/w/{i}', f'2026-10-26T10:{i:02d}:00+00:00')
                                     for i in range(30)], set())
        lines = self.frame(rows, selected=29, height=16)
        self.assertEqual(len(lines), 16)
        self.assertTrue(any('▸' in t and 'task0' in t for t, _ in lines))
        self.assertTrue(any('more rows' in t for t, _ in lines))


class RiskTests(unittest.TestCase):
    def test_overlapping_worktrees_are_flagged_both_ways(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            repo = root / 'app'
            repo.mkdir()
            run = lambda cwd, *a: subprocess.run(['git', '-c', 'user.email=a@b', '-c', 'user.name=t', *a],
                                                 cwd=cwd, check=True, capture_output=True)
            run(repo, 'init', '-q', '-b', 'main')
            (repo / 'api.py').write_text(''.join(f'line {i}\n' for i in range(1, 21)))
            run(repo, 'add', '.')
            run(repo, 'commit', '-qm', 'base')
            for name in ('auth', 'retry'):
                run(repo, 'worktree', 'add', '-q', f'../{name}', '-b', name)
                f = root / name / 'api.py'
                f.write_text(f.read_text().replace('line 5\n', f'line 5 {name}\n'))
            risks = dashboard.conflict_risks({str(root / 'auth'), str(root / 'retry')})
            self.assertEqual(risks[str(root / 'auth')][0][0], 'retry')
            self.assertEqual(risks[str(root / 'retry')][0][0], 'auth')
            self.assertEqual(dashboard.conflict_risks({str(root / 'missing'), ''}), {})


def agent_entry(identifier, pid, agent='pi', labels=('One', 'Two', 'Three')):
    item = entry(identifier, agent, 'demo', labels=labels)
    item['origin']['agent_pid'] = pid
    return item


class AnswerListTests(unittest.TestCase):
    def test_each_answer_is_one_line_and_expands_to_its_citations(self):
        row = dashboard.build_rows([agent_entry('a', 10), agent_entry('b', 11, labels=('Solo',))], set())[0]
        collapsed = dashboard.items_for(row)
        self.assertEqual([k for k, *_ in collapsed], ['entry', 'entry'])
        self.assertEqual(len(dashboard.items_for(row, expanded='a')), 5)  # 2 answers + 3 citations
        self.assertIn('One  (+2 more)', dashboard.entry_text(row['entries'][0], row, None))
        self.assertNotIn('more', dashboard.entry_text(row['entries'][1], row, None))

    def test_rendered_frame_shows_main_evidence_only_until_expanded(self):
        rows = dashboard.build_rows([agent_entry('a', 10)], set())
        text = '\n'.join(t for t, _ in dashboard.render(rows, 0, 'rows', 0, {}, 100, 24))
        self.assertIn('One  (+2 more)', text)
        self.assertNotIn('[2] Two', text)
        text = '\n'.join(t for t, _ in dashboard.render(rows, 0, 'cites', 0, {}, 100, 24, expanded='a'))
        self.assertIn('[2] Two', text)

    def test_the_agent_list_footer_points_to_the_plan_view(self):
        rows = dashboard.build_rows([agent_entry('a', 10)], set())
        self.assertIn('p plan', dashboard.render(rows, 0, 'rows', 0, {}, 100, 24)[-1][0])

    def test_long_lines_are_clipped_to_the_screen(self):
        rows = dashboard.build_rows([agent_entry('a', 10)], set())
        rows[0]['worktree'] = '/very/long/' + 'x' * 200
        lines = dashboard.render(rows, 0, 'rows', 0, {}, 60, 20, live={rows[0]['key']: 123}, notice='n' * 200)
        self.assertTrue(all(len(t) <= 60 for t, _ in lines))


class StopAgentTests(unittest.TestCase):
    def test_live_pid_needs_a_running_matching_process(self):
        row = dashboard.build_rows([agent_entry('b', 22), agent_entry('a', 11)], set())[0]
        self.assertEqual(dashboard.live_pid(row, matches=lambda pid, agent: pid == 11), 11)
        self.assertIsNone(dashboard.live_pid(row, matches=lambda pid, agent: False))
        old = dashboard.build_rows([entry('x', 'pi')], set())[0]  # made before pids were recorded
        self.assertIsNone(dashboard.live_pid(old, matches=lambda *a: True))

    def test_stop_sends_sigterm_then_reports_the_result(self):
        import signal
        sent, alive = [], iter([True, True, False])
        result = dashboard.stop_agent(5, 'pi', matches=lambda p, a: next(alive), kill=lambda p, sig: sent.append(sig),
                                      sleep=lambda s: None)
        self.assertEqual((result, sent), ('stopped', [signal.SIGTERM]))

    def test_force_uses_sigkill_and_a_stubborn_process_is_reported(self):
        import signal
        sent = []
        result = dashboard.stop_agent(5, 'pi', force=True, matches=lambda p, a: True,
                                      kill=lambda p, sig: sent.append(sig), sleep=lambda s: None)
        self.assertEqual((result, sent), ('still-running', [signal.SIGKILL]))

    def test_a_reused_pid_is_never_signalled(self):
        sent = []
        self.assertEqual(dashboard.stop_agent(5, 'pi', matches=lambda p, a: False, kill=lambda *a: sent.append(a)), 'gone')
        self.assertEqual(sent, [])

    def test_permission_errors_and_races_are_handled(self):
        def deny(pid, sig):
            raise PermissionError
        def vanish(pid, sig):
            raise ProcessLookupError
        self.assertEqual(dashboard.stop_agent(5, 'pi', matches=lambda p, a: True, kill=deny), 'refused')
        self.assertEqual(dashboard.stop_agent(5, 'pi', matches=lambda p, a: True, kill=vanish), 'gone')

    def test_pid_matches_checks_the_real_process_command(self):
        from types import SimpleNamespace
        with patch('subprocess.run', return_value=SimpleNamespace(stdout='/bin/sh ./pi\n')):
            self.assertTrue(dashboard.pid_matches(5, 'pi'))
            self.assertFalse(dashboard.pid_matches(5, 'codex'))
        with patch('subprocess.run', return_value=SimpleNamespace(stdout='')):
            self.assertFalse(dashboard.pid_matches(5, 'pi'))
        self.assertFalse(dashboard.pid_matches('x', 'pi'))


class FakeScreen:
    """getch() replays the given bytes, then -1 (nothing waiting)."""
    def __init__(self, keys):
        self.keys = list(keys)
        self.calls = []

    def getch(self):
        return self.keys.pop(0) if self.keys else -1

    def nodelay(self, flag):
        self.calls.append(('nodelay', flag))

    def timeout(self, ms):
        self.calls.append(('timeout', ms))


class ReadKeyTests(unittest.TestCase):
    def key(self, *bytes_):
        import curses
        return dashboard.read_key(FakeScreen(bytes_), curses), curses

    def test_ordinary_keys_pass_straight_through(self):
        self.assertEqual(self.key(ord('q'))[0], ord('q'))
        self.assertEqual(self.key(-1)[0], -1)
        import curses
        self.assertEqual(self.key(curses.KEY_DOWN)[0], curses.KEY_DOWN)

    def test_a_lone_escape_is_still_escape(self):
        screen = FakeScreen([27])
        import curses
        self.assertEqual(dashboard.read_key(screen, curses), 27)
        self.assertEqual(screen.calls[-1], ('timeout', 1000))  # blocking read restored

    def test_arrows_in_either_cursor_mode_and_with_modifiers(self):
        import curses
        for seq, want in [((27, 91, 66), curses.KEY_DOWN), ((27, 79, 65), curses.KEY_UP),
                          ((27, 91, 67), curses.KEY_RIGHT), ((27, 91, 68), curses.KEY_LEFT),
                          ((27, 91, 49, 59, 50, 66), curses.KEY_DOWN)]:
            self.assertEqual(dashboard.read_key(FakeScreen(seq), curses), want, seq)

    def test_other_sequences_are_swallowed_not_treated_as_quit(self):
        import curses
        for seq in [(27, 91, 60, 54, 52, 59, 49, 48, 59, 53, 77),   # mouse wheel report
                    (27, 91, 53, 126),                                # Page Up
                    (27, ord('x')),                                   # Alt-x
                    (27, 91, 63, 49, 117)]:                           # keyboard-protocol report
            screen = FakeScreen(seq)
            self.assertEqual(dashboard.read_key(screen, curses), -1, seq)
            self.assertEqual(screen.keys, [], seq)  # nothing left over to be misread as a key

    def test_the_bytes_after_a_sequence_stay_for_the_next_read(self):
        import curses
        screen = FakeScreen([27, 91, 66, ord('q')])
        self.assertEqual(dashboard.read_key(screen, curses), curses.KEY_DOWN)
        self.assertEqual(dashboard.read_key(screen, curses), ord('q'))


class OnceTests(unittest.TestCase):
    def test_once_prints_a_plain_frame(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, XDG_STATE_HOME=temp), \
             patch('sys.stdout', new=StringIO()) as out:
            self.assertEqual(dashboard.main(['--once']), 0)
        self.assertIn('0 agents', out.getvalue())


if __name__ == '__main__':
    unittest.main()
