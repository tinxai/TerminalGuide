"""Plans for parallel agents: validation, waves, statuses and the attention list."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from io import StringIO
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'skills/pageguide/scripts'))
import dashboard
import plan as planning

PLAN = dict(name='checkout', tasks=[
    dict(id='schema', title='Fix schema', agent='codex'),
    dict(id='auth', agent='claude', depends_on=['schema']),
    dict(id='retry', agent='pi', depends_on=['auth']),
    dict(id='docs')])


def row(label, agent='claude', worktree=None, branch=None, new=0):
    return dict(key=(worktree or f'/w/{label}', agent, label), label=label, agent=agent,
                worktree=worktree or f'/w/{label}', branch=branch or label, new=new, entries=[], unseen=set())


class ValidationTests(unittest.TestCase):
    def test_normalises_a_good_plan_and_numbers_the_waves(self):
        plan = planning.validate(PLAN)
        self.assertEqual(planning.waves(plan), dict(schema=1, auth=2, retry=3, docs=1))
        self.assertEqual(plan['tasks'][3], dict(id='docs', title='', agent='', depends_on=[]))

    def test_rejects_bad_plans_with_a_reason(self):
        def bad(tasks, **extra):
            with self.assertRaises(ValueError):
                planning.validate(dict(tasks=tasks, **extra))
        bad([])
        bad([dict(id='a'), dict(id='a')])                                  # duplicate
        bad([dict(id='a', depends_on=['ghost'])])                          # unknown dependency
        bad([dict(id='a', depends_on=['a'])])                              # itself
        bad([dict(id='a', depends_on=['b']), dict(id='b', depends_on=['a'])])  # loop
        bad([dict(id='bad id')])
        bad([dict(id='a', title='x\ny')])
        bad([dict(id='a')], name='../escape')
        bad([dict(id=f't{i}') for i in range(61)])
        with self.assertRaises(ValueError):
            planning.validate([])


class PlanFileTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        patcher = patch.dict(os.environ, XDG_STATE_HOME=str(self.root / 'state'))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.file = self.root / 'plan.json'
        self.file.write_text(json.dumps(PLAN))

    def test_loading_a_plan_never_writes_anything(self):
        before = self.file.read_bytes()
        state = planning.load_file(self.file)
        self.assertEqual(state['path'], str(self.file))
        self.assertEqual(state['done'], set())
        self.assertEqual(self.file.read_bytes(), before)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ['plan.json'])

    def test_done_true_in_the_file_counts_as_done(self):
        data = json.loads(self.file.read_text())
        data['tasks'][0]['done'] = True
        data['tasks'][1]['done'] = 'yes'  # only a real true counts
        self.file.write_text(json.dumps(data))
        self.assertEqual(planning.load_file(self.file)['done'], {'schema'})

    def test_invalid_files_are_reported_not_repaired(self):
        self.file.write_text('{nope')
        with self.assertRaises(ValueError):
            planning.load_file(self.file)
        with self.assertRaises(OSError):
            planning.load_file(self.root / 'missing.json')

    def test_file_discovery_order(self):
        sub = self.root / 'repo' / 'src'
        sub.mkdir(parents=True)
        (self.root / 'repo' / '.git').mkdir()
        (self.root / 'repo' / planning.DEFAULT_FILE).write_text(json.dumps(PLAN))
        with patch('pathlib.Path.cwd', return_value=sub), patch.dict(os.environ, {}, clear=False):
            os.environ.pop('PAGEGUIDE_PLAN', None)
            self.assertEqual(planning.find_file(), self.root / 'repo' / planning.DEFAULT_FILE)
            os.environ['PAGEGUIDE_PLAN'] = str(self.file)
            self.assertEqual(planning.find_file(), self.file)
            self.assertEqual(planning.find_file('/x/y.json'), Path('/x/y.json'))
        elsewhere = self.root / 'other'
        elsewhere.mkdir()
        (elsewhere / '.git').mkdir()
        with patch('pathlib.Path.cwd', return_value=elsewhere), patch.dict(os.environ, {}, clear=False):
            os.environ.pop('PAGEGUIDE_PLAN', None)
            self.assertIsNone(planning.find_file())  # stops at the repo root, does not climb further

    def test_cli_prints_waves_and_errors_cleanly(self):
        with patch('sys.stdout', new=StringIO()) as out:
            self.assertEqual(planning.main([str(self.file)]), 0)
        self.assertIn('Wave 2', out.getvalue())
        self.assertIn('4 tasks in 3 waves', out.getvalue())
        with patch('sys.stderr', new=StringIO()):
            self.assertEqual(planning.main([str(self.root / 'nope.json')]), 2)

    def test_there_are_no_commands_that_write_plans(self):
        for name in ('save', 'set_done', 'state_path', 'plans_dir'):
            self.assertFalse(hasattr(planning, name), name)


class StatusTests(unittest.TestCase):
    plan = planning.validate(PLAN)

    def stat(self, done=(), rows=(), live=None):
        return planning.statuses(self.plan, set(done), list(rows), live or {})

    def test_status_follows_evidence_processes_and_confirmation(self):
        self.assertEqual(self.stat(), dict(schema='ready', auth='blocked', retry='blocked', docs='ready'))
        s = self.stat(done={'schema'}, rows=[row('auth')], live={})
        self.assertEqual((s['schema'], s['auth'], s['retry']), ('done', 'review', 'blocked'))
        auth = row('auth')
        s = self.stat(done={'schema'}, rows=[auth], live={auth['key']: 99})
        self.assertEqual(s['auth'], 'running')
        self.assertEqual(self.stat(done={'schema', 'auth'})['retry'], 'ready')

    def test_attention_flags_early_starts_overlaps_and_review(self):
        retry, auth = row('retry', 'pi'), row('auth')
        notes = planning.attention(self.plan, {'schema'}, [retry, auth], {auth['key']: 5},
                                   risks={auth['worktree']: [('retry', ['api.py'])]})
        text = ' | '.join(t for _, t in notes)
        self.assertIn('retry started before auth was marked done', text)
        self.assertIn('auth and retry changed the same lines (api.py)', text)
        self.assertIn('retry stopped and has', text)
        self.assertIn('docs is ready to start', text)
        self.assertEqual(text.count('changed the same lines'), 1)  # reported once, not from both sides

    def test_everything_done_says_so(self):
        notes = planning.attention(self.plan, {'schema', 'auth', 'retry', 'docs'}, [], {})
        self.assertEqual(notes, [('ready', 'Every task is marked done.')])

    def test_rows_only_match_tasks_by_label(self):
        matched = planning.rows_by_task(self.plan, [row('auth'), row('unrelated')])
        self.assertEqual(list(matched), ['auth'])


class MarksTests(unittest.TestCase):
    def test_your_done_marks_live_in_the_dashboard_and_not_in_the_plan_file(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, XDG_STATE_HOME=temp):
            plan_file = Path(temp) / 'plan.json'
            plan_file.write_text(json.dumps(PLAN))
            before = plan_file.read_bytes()
            dashboard.set_confirmed(str(plan_file), 'schema', True)
            state, problem = dashboard.read_plan(str(plan_file))
            self.assertEqual((problem, state['done']), ('', {'schema'}))
            dashboard.save_seen({'a'})                              # saving seen keeps the marks
            self.assertEqual(dashboard.load_confirmed(str(plan_file)), {'schema'})
            dashboard.set_confirmed(str(plan_file), 'schema', False)
            self.assertEqual(dashboard.read_plan(str(plan_file))[0]['done'], set())
            self.assertEqual(plan_file.read_bytes(), before)

    def test_a_missing_or_broken_plan_gives_a_reason(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, XDG_STATE_HOME=temp):
            self.assertIn('Cannot read plan', dashboard.read_plan(str(Path(temp) / 'x.json'))[1])
            with patch('plan.find_file', return_value=None):
                self.assertIn('No plan file', dashboard.read_plan()[1])


class PlanScreenTests(unittest.TestCase):
    def test_screen_shows_waves_dependencies_and_attention_within_the_width(self):
        plan = planning.validate(PLAN)
        state = dict(plan=plan, done={'schema'})
        auth = row('auth')
        lines = dashboard.plan_screen(state, [auth, row('retry', 'pi')], {auth['key']: 7},
                                      {auth['worktree']: [('retry', ['api.py'])]}, 'auth', 70, 24)
        text = '\n'.join(t for t, _ in lines)
        self.assertEqual(len(lines), 24)
        self.assertTrue(all(len(t) <= 70 for t, _ in lines))
        for expected in ('1/4 done', 'Needs attention', 'Wave 3  (after wave 2)', '↳ after schema ✓', '▸ ▶ auth'):
            self.assertIn(expected, text)
        self.assertEqual(dashboard.task_order(plan, {'schema'}, [], {}), ['schema', 'docs', 'auth', 'retry'])

    def test_a_small_screen_still_keeps_the_selected_task_visible(self):
        plan = planning.validate(dict(name='big', tasks=[dict(id=f't{i}') for i in range(30)]))
        state = dict(plan=plan, done=set())
        text = '\n'.join(t for t, _ in dashboard.plan_screen(state, [], {}, {}, 't29', 80, 14))
        self.assertIn('▸ ○ t29', text)


if __name__ == '__main__':
    unittest.main()
