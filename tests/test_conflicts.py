"""Overlap detection between parallel agents' worktrees."""
import json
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
import conflicts


def hunk(old, new=None, **extra):
    return dict(old=old, new=new or old, **extra)


class HunkTests(unittest.TestCase):
    def test_parse_edit_insert_delete_and_new_file(self):
        diff = '''diff --git a/a.py b/a.py
--- a/a.py
+++ b/a.py
@@ -10,2 +10,2 @@
-x
--- not a header
+y
@@ -20,0 +21,3 @@
+a
@@ -30,2 +32,0 @@
-gone
diff --git a/new.py b/new.py
--- /dev/null
+++ b/new.py
@@ -0,0 +1,4 @@
+n
diff --git a/old.py b/old.py
--- a/old.py
+++ /dev/null
@@ -1,3 +0,0 @@
-d
'''
        files = conflicts.parse_hunks(diff)
        self.assertEqual(files['a.py'][0], dict(old=(10, 11), new=(10, 11)))
        self.assertEqual(files['a.py'][1], dict(old=(20, 19), new=(21, 23)))
        self.assertEqual(files['a.py'][2], dict(old=(30, 31), new=(32, 31)))
        self.assertTrue(files['new.py'][0]['added'])
        self.assertEqual(files['old.py'][0]['old'], (1, 3))

    def test_overlap_rules(self):
        o = conflicts.overlap
        self.assertTrue(o(hunk((10, 12)), hunk((12, 14))))
        self.assertFalse(o(hunk((10, 12)), hunk((13, 14))))
        self.assertTrue(o(hunk((10, 12)), hunk((11, 10))))   # insertion inside a changed span
        self.assertFalse(o(hunk((10, 12)), hunk((20, 19))))  # insertion elsewhere
        self.assertTrue(o(hunk((5, 4)), hunk((5, 4))))       # same insertion point
        self.assertFalse(o(hunk((5, 4)), hunk((6, 5))))
        self.assertTrue(o(hunk((0, -1), added=True), hunk((0, -1), added=True)))  # both created the file

    def test_compare_separates_overlap_from_same_file(self):
        left = {'a.py': [hunk((1, 3))], 'b.py': [hunk((1, 1))], 'only.py': [hunk((1, 1))]}
        right = {'a.py': [hunk((3, 4))], 'b.py': [hunk((9, 9))]}
        overlaps, shared = conflicts.compare(left, right)
        self.assertEqual([p for p, _ in overlaps], ['a.py'])
        self.assertEqual([p for p, _ in shared], ['b.py'])


class WorktreeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        patcher = patch.dict(os.environ, XDG_STATE_HOME=str(self.root / 'state'))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.repo = self.root / 'app'
        self.repo.mkdir()
        self.git(self.repo, 'init', '-q', '-b', 'main')
        (self.repo / 'api.py').write_text(''.join(f'line {i}\n' for i in range(1, 31)))
        self.git(self.repo, 'add', '.')
        self.git(self.repo, 'commit', '-qm', 'base')
        for name in ('auth', 'retry', 'tests'):
            self.git(self.repo, 'worktree', 'add', '-q', f'../{name}', '-b', name)

    def git(self, cwd, *args):
        subprocess.run(['git', '-c', 'user.email=a@b', '-c', 'user.name=t', *args], cwd=cwd,
                       check=True, capture_output=True)

    def edit(self, name, old, new, commit=True):
        path = self.root / name / 'api.py'
        path.write_text(path.read_text().replace(old, new))
        if commit:
            self.git(self.root / name, 'commit', '-qam', name)

    def run_cli(self, *args):
        with patch('sys.stdout', new=StringIO()) as out:
            code = conflicts.main(['--repo', str(self.repo), *args])
        return code, out.getvalue()

    def test_reports_overlap_and_cites_both_sides(self):
        self.edit('auth', 'line 10\n', 'line 10 AUTH\n')
        self.edit('retry', 'line 10\n', 'line 10 RETRY\n', commit=False)  # uncommitted still counts
        (self.root / 'tests/docs.md').write_text('x')
        code, out = self.run_cli('--json')
        self.assertEqual(code, 0)
        data = json.loads(out)
        pairs = {(p['a'], p['b']): p for p in data['pairs']}
        risky = pairs[('auth', 'retry')]
        self.assertEqual(risky['overlap'][0]['path'], 'api.py')
        self.assertEqual(pairs[('auth', 'tests')]['overlap'], [])
        self.assertEqual(len(data['citations']), 2)
        self.assertEqual(risky['git_conflicts'], [])  # retry is uncommitted, so git sees a clean merge

    def test_text_report_marks_the_risk_and_says_how_to_open_the_evidence(self):
        self.edit('auth', 'line 10\n', 'line 10 AUTH\n')
        self.edit('retry', 'line 10\n', 'line 10 RETRY\n', commit=False)
        for herdr, hint in (('1', 'Ctrl-click'), ('', 'pg open --latest')):
            with patch.dict(os.environ, {'HERDR_ENV': herdr}):
                code, out = self.run_cli()
            self.assertEqual(code, 0)
            self.assertIn('⚠ CONFLICT RISK', out)
            self.assertIn('https://pageguide.invalid/evidence/', out)
            self.assertIn(hint, out)
        self.assertNotIn('⚠ SAME FILE', out)

    def test_disjoint_edits_are_only_same_file(self):
        self.edit('auth', 'line 3\n', 'line 3 AUTH\n')
        self.edit('retry', 'line 25\n', 'line 25 RETRY\n')
        _, out = self.run_cli('--json')
        pair = next(p for p in json.loads(out)['pairs'] if (p['a'], p['b']) == ('auth', 'retry'))
        self.assertEqual(pair['overlap'], [])
        self.assertEqual(pair['same_file'], ['api.py'])

    def test_git_confirms_committed_conflicts(self):
        self.edit('auth', 'line 10\n', 'line 10 AUTH\n')
        self.edit('retry', 'line 10\n', 'line 10 RETRY\n')
        _, out = self.run_cli('--json', '--no-cite')
        pair = next(p for p in json.loads(out)['pairs'] if (p['a'], p['b']) == ('auth', 'retry'))
        self.assertIn(pair['git_conflicts'], (['api.py'], None))  # None on a git older than 2.38

    def test_needs_two_worktrees(self):
        lone = self.root / 'lone'
        lone.mkdir()
        self.git(lone, 'init', '-q', '-b', 'main')
        (lone / 'x').write_text('x')
        self.git(lone, 'add', '.')
        self.git(lone, 'commit', '-qm', 'i')
        with patch('sys.stderr', new=StringIO()):
            self.assertEqual(conflicts.main(['--repo', str(lone)]), 2)


if __name__ == '__main__':
    unittest.main()
