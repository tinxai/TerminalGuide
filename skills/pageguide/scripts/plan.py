"""A plan for parallel agents: tasks, what each depends on, and where each one stands."""
import argparse
from datetime import datetime, timezone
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


def plans_dir():
    from herdr_integration import storage_dir
    return storage_dir() / 'plans'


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


def state_path(name):
    return plans_dir() / f'{name}.json'


def save(plan, done=None):
    path = state_path(plan['name'])
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    state = dict(plan=plan, done=sorted(done or []), saved=datetime.now(timezone.utc).isoformat())
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
        json.dump(state, stream, ensure_ascii=True, indent=1)
    return path


def load(name=None):
    """The named plan's state, or the most recently saved one; None when there is none."""
    folder = plans_dir()
    if not folder.is_dir():
        return None
    if name:
        files = [state_path(name)] if ID.match(name) and state_path(name).is_file() else []
    else:
        files = sorted(folder.glob('*.json'), key=lambda f: f.stat().st_mtime, reverse=True)
    for file in files:
        try:
            state = json.loads(file.read_text(encoding='utf-8'))
            return dict(plan=validate(state['plan']), done=set(state.get('done', [])),
                        saved=state.get('saved', ''))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return None


def set_done(name, task, value):
    state = load(name)
    if not state:
        raise ValueError('No such plan.')
    if task not in {t['id'] for t in state['plan']['tasks']}:
        raise ValueError(f'{task!r} is not a task in {state["plan"]["name"]}.')
    (state['done'].add if value else state['done'].discard)(task)
    save(state['plan'], state['done'])
    return state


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
            notes.append(('warn', f"{tid} started before {', '.join(open_deps)} {'was' if len(open_deps) == 1 else 'were'} confirmed done"))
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
            notes.append(('review', f'{tid} stopped and has {unseen or "its"} evidence to review; press d to confirm it done'))
        elif stat[tid] == 'ready':
            notes.append(('ready', f"{tid} is ready to start" + (f" ({names[tid]['agent']})" if names[tid]['agent'] else '')))
    if stat and all(v == 'done' for v in stat.values()):
        notes.append(('ready', 'Every task is confirmed done.'))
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
    parser = argparse.ArgumentParser(prog='pageguide.py plan', description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('add', help='Save a plan from a JSON file').add_argument('file')
    show = sub.add_parser('show', help='Print a plan by waves (default: the latest)')
    show.add_argument('name', nargs='?')
    for word, text in (('done', 'Confirm a task done'), ('undone', 'Mark a task not done again')):
        p = sub.add_parser(word, help=text)
        p.add_argument('task')
        p.add_argument('--plan')
    sub.add_parser('list', help='List saved plans')
    sub.add_parser('remove', help='Delete a saved plan').add_argument('name')
    args = parser.parse_args(argv)
    try:
        if args.action == 'add':
            data = json.loads(Path(args.file).expanduser().read_text(encoding='utf-8'))
            plan = validate(data)
            old = load(plan['name'])
            save(plan, old['done'] & {t['id'] for t in plan['tasks']} if old else None)
            print(f"Saved plan {plan['name']!r}: {len(plan['tasks'])} tasks in {max(waves(plan).values())} waves.")
            print('Start each agent with PAGEGUIDE_LABEL=<task id> so the dashboard can match it to its task.')
        elif args.action in ('done', 'undone'):
            state = set_done(args.plan, args.task, args.action == 'done')
            print(f"{args.task}: {'confirmed done' if args.action == 'done' else 'marked not done'} in {state['plan']['name']}.")
        elif args.action == 'list':
            folder = plans_dir()
            found = sorted(f.stem for f in folder.glob('*.json')) if folder.is_dir() else []
            print('\n'.join(found) if found else 'No plans saved. Create one with: pg plan add PLAN.json')
        elif args.action == 'remove':
            if not ID.match(args.name) or not state_path(args.name).is_file():
                raise ValueError('No such plan.')
            state_path(args.name).unlink()
            print(f'Removed {args.name}.')
        else:
            state = load(args.name)
            if not state:
                raise ValueError('No plan saved. Create one with: pg plan add PLAN.json')
            print(f"Plan {state['plan']['name']}")
            for kind, text, _ in plan_lines(state['plan'], state['done'], [], {}):
                print(text)
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print('pageguide: ' + str(exc), file=sys.stderr)
        return 2
