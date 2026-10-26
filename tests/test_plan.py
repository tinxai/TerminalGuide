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


class StateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        patcher = patch.dict(os.environ, XDG_STATE_HOME=self.temp.name)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_save_load_and_done_round_trip(self):
        plan = planning.validate(PLAN)
        planning.save(plan)
        self.assertEqual(planning.load('checkout')['done'], set())
        planning.set_done('checkout', 'schema', True)
        self.assertEqual(planning.load()['done'], {'schema'})
        planning.set_done('checkout', 'schema', False)
        self.assertEqual(planning.load('checkout')['done'], set())
        with self.assertRaises(ValueError):
            planning.set_done('checkout', 'ghost', True)
        self.assertEqual(oct(planning.state_path('checkout').stat().st_mode & 0o777), '0o600')

    def test_latest_plan_wins_and_corrupt_files_are_skipped(self):
        planning.save(planning.validate(PLAN))
        other = planning.validate(dict(name='later', tasks=[dict(id='x')]))
        planning.save(other)
        os.utime(planning.state_path('checkout'), (1, 1))
        self.assertEqual(planning.load()['plan']['name'], 'later')
        planning.state_path('later').write_text('{nope')
        self.assertEqual(planning.load()['plan']['name'], 'checkout')
        self.assertIsNone(planning.load('../etc/passwd'))

    def test_re_adding_a_plan_keeps_confirmed_tasks_that_still_exist(self):
        plan_file = Path(self.temp.name) / 'p.json'
        plan_file.write_text(json.dumps(PLAN))
        with patch('sys.stdout', new=StringIO()):
            planning.main(['add', str(plan_file)])
            planning.main(['done', 'schema', '--plan', 'checkout'])
        smaller = dict(PLAN, tasks=PLAN['tasks'][1:] + [dict(id='extra')])
        smaller['tasks'][0] = dict(id='auth', agent='claude')
        plan_file.write_text(json.dumps(smaller))
        with patch('sys.stdout', new=StringIO()):
            planning.main(['add', str(plan_file)])
        self.assertEqual(planning.load('checkout')['done'], set())  # 'schema' is gone from the plan

    def test_cli_list_show_remove(self):
        plan_file = Path(self.temp.name) / 'p.json'
        plan_file.write_text(json.dumps(PLAN))
        with patch('sys.stdout', new=StringIO()) as out:
            planning.main(['add', str(plan_file)])
            planning.main(['list'])
            planning.main(['show'])
            planning.main(['remove', 'checkout'])
        text = out.getvalue()
        self.assertIn('4 tasks in 3 waves', text)
        self.assertIn('Wave 2', text)
        self.assertIsNone(planning.load())
        with patch('sys.stderr', new=StringIO()):
            self.assertEqual(planning.main(['remove', 'checkout']), 2)
            self.assertEqual(planning.main(['add', str(plan_file) + '.missing']), 2)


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
        self.assertIn('retry started before auth was confirmed done', text)
        self.assertIn('auth and retry changed the same lines (api.py)', text)
        self.assertIn('retry stopped and has', text)
        self.assertIn('docs is ready to start', text)
        self.assertEqual(text.count('changed the same lines'), 1)  # reported once, not from both sides

    def test_everything_done_says_so(self):
        notes = planning.attention(self.plan, {'schema', 'auth', 'retry', 'docs'}, [], {})
        self.assertEqual(notes, [('ready', 'Every task is confirmed done.')])

    def test_rows_only_match_tasks_by_label(self):
        matched = planning.rows_by_task(self.plan, [row('auth'), row('unrelated')])
        self.assertEqual(list(matched), ['auth'])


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
