"""A plan for parallel agents: tasks, what each depends on, and where each one stands."""
import argparse
import json
import os
from pathlib import Path
import re
import sys

ID = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,39}$')
MAX_TASKS = 60
ICONS = {'done': '✓', 'running': '▶', 'review': '◐', 'blocked': '⏸', 'ready': '○'}
WORDS = {'done': 'done', 'running': 'running', 'review': 'awaiting your review',
         'blocked': 'blocked', 'ready': 'ready to start'}


def clean_text(value, field, limit=200):
    if not isinstance(value, str) or len(value) > limit or any(ord(c) < 32 for c in value):
        raise ValueError(f'{field} must be plain text of at most {limit} characters.')
    return value.strip()


def validate(data):
    """Normalise a plan: {name, tasks:[{id, title, agent, depends_on}]}. Raises ValueError."""
    if not isinstance(data, dict) or not isinstance(data.get('tasks'), list) or not data['tasks']:
        raise ValueError('A plan is an object with a non-empty "tasks" list.')
    if len(data['tasks']) > MAX_TASKS:
        raise ValueError(f'A plan holds at most {MAX_TASKS} tasks.')
    name = clean_text(data.get('name') or 'plan', 'name', 60)
    if not ID.match(name):
        raise ValueError('Plan name may use letters, digits, dot, dash and underscore.')
    tasks, seen = [], set()
    for raw in data['tasks']:
        if not isinstance(raw, dict) or not isinstance(raw.get('id'), str) or not ID.match(raw['id']):
            raise ValueError('Every task needs an "id" of letters, digits, dot, dash or underscore.')
        if raw['id'] in seen:
            raise ValueError(f"Task id {raw['id']!r} appears twice.")
        seen.add(raw['id'])
        deps = raw.get('depends_on', [])
        if not isinstance(deps, list) or any(not isinstance(d, str) for d in deps):
            raise ValueError(f"{raw['id']}: depends_on must be a list of task ids.")
        tasks.append(dict(id=raw['id'], title=clean_text(raw.get('title', ''), 'title'),
                          agent=clean_text(raw.get('agent', ''), 'agent', 40), depends_on=list(dict.fromkeys(deps))))
    for task in tasks:
        for dep in task['depends_on']:
            if dep not in seen:
                raise ValueError(f"{task['id']} depends on {dep!r}, which is not a task in this plan.")
            if dep == task['id']:
                raise ValueError(f"{task['id']} cannot depend on itself.")
    plan = dict(name=name, tasks=tasks)
    waves(plan)  # rejects cycles
    return plan


def waves(plan):
    """{task id: wave number}. Wave 1 has no dependencies; a task is one wave after its last dependency."""
    deps = {t['id']: t['depends_on'] for t in plan['tasks']}
    level, visiting = {}, set()

    def depth(task):
        if task in level:
            return level[task]
        if task in visiting:
            raise ValueError(f'The dependencies form a loop through {task!r}.')
        visiting.add(task)
        level[task] = 1 + max((depth(d) for d in deps[task]), default=0)
        visiting.discard(task)
        return level[task]

    for task in deps:
        depth(task)
    return level


DEFAULT_FILE = 'pageguide-plan.json'


def find_file(path=None):
    """The plan file to read: the given path, $PAGEGUIDE_PLAN, or pageguide-plan.json in this folder or its repo root."""
    explicit = path or os.environ.get('PAGEGUIDE_PLAN')
    if explicit:
        return Path(explicit).expanduser()
    here = Path.cwd()
    for folder in (here, *here.parents):
        if (folder / DEFAULT_FILE).is_file():
            return folder / DEFAULT_FILE
        if (folder / '.git').exists():
            break
    return None


def load_file(path):
    """Read and validate a plan file. Returns dict(plan, done, path); never writes anything.

    A task with "done": true in the file counts as confirmed done."""
    path = Path(path).expanduser()
    data = json.loads(path.read_text(encoding='utf-8'))
    plan = validate(data)
    flagged = {t['id'] for t in data['tasks'] if isinstance(t, dict) and t.get('done') is True}
    return dict(plan=plan, done=flagged, path=str(path.resolve()))


def rows_by_task(plan, rows):
    """Match dashboard rows to tasks by label (the PAGEGUIDE_LABEL an agent was started with)."""
    ids = {t['id'] for t in plan['tasks']}
    found = {}
    for row in rows:
        if row.get('label') in ids:
            found.setdefault(row['label'], []).append(row)
    return found


def statuses(plan, done, rows, live):
    """{task id: status}: done, running, review (has evidence, not running), blocked or ready.

    live maps a row key to its running process id (or None)."""
    matched = rows_by_task(plan, rows)
    result = {}
    for task in plan['tasks']:
        mine = matched.get(task['id'], [])
        running = any(live.get(r['key']) for r in mine)
        if task['id'] in done:
            result[task['id']] = 'done'
        elif running:
            result[task['id']] = 'running'
        elif mine:
            result[task['id']] = 'review'
        elif all(d in done for d in task['depends_on']):
            result[task['id']] = 'ready'
        else:
            result[task['id']] = 'blocked'
    return result


def attention(plan, done, rows, live, risks=None):
    """What needs the developer's eyes, most urgent first: [(kind, text)]."""
    stat, matched = statuses(plan, done, rows, live), rows_by_task(plan, rows)
    notes, names = [], {t['id']: t for t in plan['tasks']}
    for task in plan['tasks']:
        tid = task['id']
        open_deps = [d for d in task['depends_on'] if d not in done]
        if stat[tid] in ('running', 'review') and open_deps:
            notes.append(('warn', f"{tid} started before {', '.join(open_deps)} {'was' if len(open_deps) == 1 else 'were'} marked done"))
    by_branch = {r.get('branch'): r['label'] for t in matched.values() for r in t}
    for task_id, task_rows in matched.items():
        for row in task_rows:
            for other, files in (risks or {}).get(row['worktree'], []):
                partner = by_branch.get(other) or other
                key = tuple(sorted((task_id, partner)))
                text = f"{key[0]} and {key[1]} changed the same lines ({', '.join(files[:3])})"
                if ('warn', text) not in notes:
                    notes.append(('warn', text))
    for task in plan['tasks']:
        tid = task['id']
        unseen = sum(r.get('new', 0) for r in matched.get(tid, []))
        if stat[tid] == 'review':
            notes.append(('review', f'{tid} stopped and has {unseen or "its"} evidence to review; press d to mark it done'))
        elif stat[tid] == 'ready':
            notes.append(('ready', f"{tid} is ready to start" + (f" ({names[tid]['agent']})" if names[tid]['agent'] else '')))
    if stat and all(v == 'done' for v in stat.values()):
        notes.append(('ready', 'Every task is marked done.'))
    return notes


def plan_lines(plan, done, rows, live, risks=None):
    """Text view grouped by wave: [(kind, text, task id or None)]. kind: head, task, dep, warn, dim."""
    stat, wave, matched = statuses(plan, done, rows, live), waves(plan), rows_by_task(plan, rows)
    out = []
    for number in sorted(set(wave.values())):
        out.append(('head', f"Wave {number}" + ('  (can start now)' if number == 1 else f'  (after wave {number - 1})'), None))
        for task in plan['tasks']:
            if wave[task['id']] != number:
                continue
            tid, mine = task['id'], matched.get(task['id'], [])
            agent = task['agent'] or (mine[0]['agent'] if mine else '')
            new = sum(r.get('new', 0) for r in mine)
            bits = [WORDS[stat[tid]]] + ([f'{new} new'] if new else [])
            out.append(('task', f"{ICONS[stat[tid]]} {tid:<16} {agent:<8} {' · '.join(bits)}"
                        + (f"   {task['title']}" if task['title'] else ''), tid))
            if task['depends_on']:
                marks = ', '.join(f"{d} {ICONS[stat[d]]}" for d in task['depends_on'])
                out.append(('dep', f'    ↳ after {marks}', tid))
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(prog='pageguide.py plan', description='Read a plan file and print it by waves (read-only)')
    parser.add_argument('file', nargs='?', help=f'Plan JSON (default: $PAGEGUIDE_PLAN or {DEFAULT_FILE})')
    args = parser.parse_args(argv)
    try:
        path = find_file(args.file)
        if not path:
            raise ValueError(f'No plan file. Pass one, set PAGEGUIDE_PLAN, or create {DEFAULT_FILE}.')
        state = load_file(path)
        plan = state['plan']
        print(f"Plan {plan['name']}  ({state['path']})")
        for kind, text, _ in plan_lines(plan, state['done'], [], {}):
            print(text)
        print(f"{len(plan['tasks'])} tasks in {max(waves(plan).values())} waves. Start each agent with PAGEGUIDE_LABEL=<task id>.")
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print('pageguide: ' + str(exc), file=sys.stderr)
        return 2
