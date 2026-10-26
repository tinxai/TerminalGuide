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


class OnceTests(unittest.TestCase):
    def test_once_prints_a_plain_frame(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, XDG_STATE_HOME=temp), \
             patch('sys.stdout', new=StringIO()) as out:
            self.assertEqual(dashboard.main(['--once']), 0)
        self.assertIn('0 agents', out.getvalue())


if __name__ == '__main__':
    unittest.main()
