"""Full-screen terminal dashboard: one row per agent, with its evidence, new/seen state and overlaps."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

SCRIPT = Path(__file__).resolve().with_name('pageguide.py')
RISK_REFRESH = 15  # seconds between overlap checks (they run git in each worktree)
KEYS = '↑↓ agent  → answers  Enter open  p plan  r seen  u new  x stop  c overlaps  q quit'


def state_path():
    from herdr_integration import storage_dir
    return storage_dir() / 'dashboard-state.json'


def read_state():
    """The dashboard's own reading marks: opened answers, and tasks you confirmed done per plan file."""
    try:
        data = json.loads(state_path().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    return dict(seen=[x for x in data.get('seen', []) if isinstance(x, str)],
                confirmed={k: [t for t in v if isinstance(t, str)] for k, v in (data.get('confirmed') or {}).items()
                           if isinstance(v, list)} if isinstance(data.get('confirmed'), dict) else {})


def write_state(data):
    try:
        path = state_path()
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(data, stream)
    except OSError:
        pass  # the dashboard works without remembering


def load_seen():
    return set(read_state()['seen'])


def save_seen(seen):
    data = read_state()
    data['seen'] = sorted(seen)[-5000:]
    write_state(data)


def plan_key(plan_path):
    return str(Path(plan_path).expanduser().resolve())


def load_confirmed(plan_path):
    return set(read_state()['confirmed'].get(plan_key(plan_path), []))


def set_confirmed(plan_path, task, value):
    """Your own mark that a task is done. It lives here, never in the plan file."""
    data = read_state()
    key = plan_key(plan_path)
    marks = set(data['confirmed'].get(key, []))
    (marks.add if value else marks.discard)(task)
    data['confirmed'][key] = sorted(marks)
    write_state(data)


def read_plan(path_arg=None):
    """(state, problem): the plan file's tasks plus your marks; a problem string when there is none or it is invalid."""
    import plan as planning
    path = planning.find_file(path_arg)
    if not path:
        return None, f'No plan file. Run with --plan FILE, set PAGEGUIDE_PLAN, or create {planning.DEFAULT_FILE}.'
    try:
        state = planning.load_file(path)
    except (OSError, ValueError) as exc:
        return None, f'Cannot read plan {path}: {exc}'
    state['done'] = state['done'] | load_confirmed(state['path'])
    return state, ''


def build_rows(entries, seen):
    """Group index entries (newest first) into one row per agent and worktree."""
    rows = {}
    for item in entries:
        o = item.get('origin') or {}
        key = (o.get('worktree') or o.get('cwd') or '', o.get('agent', 'unknown'), o.get('label', ''))
        row = rows.setdefault(key, dict(key=key, agent=o.get('agent', 'unknown'), label=o.get('label', ''),
                                        worktree=o.get('worktree') or o.get('cwd') or '',
                                        repo=o.get('repo', ''), branch=o.get('branch', ''),
                                        entries=[], time=item['time']))
        row['entries'].append(item)
    for row in rows.values():
        row['unseen'] = {e['id'] for e in row['entries'] if e['id'] not in seen}
        row['new'] = len(row['unseen'])
        row['citations'] = [(e, c) for e in row['entries'] for c in e.get('citations') or []]
    return sorted(rows.values(), key=lambda r: r['time'], reverse=True)


def row_name(row):
    return ' · '.join(x for x in (row['agent'], row['label']) if x)


def row_where(row):
    return f"{row['repo']}@{row['branch']}" if row['repo'] and row['branch'] else row['repo'] or row['worktree']


def conflict_risks(worktrees):
    """{worktree path: [(other branch, [files])]} for worktrees whose changes overlap."""
    import conflicts
    risks, repos = {}, {}
    for path in worktrees:
        if not path or not Path(path).is_dir():
            continue
        try:
            top = conflicts.git(path, 'rev-parse', '--show-toplevel').stdout.strip()
            common = Path(conflicts.git(top, 'rev-parse', '--git-common-dir').stdout.strip())
            repos.setdefault(str((common if common.is_absolute() else Path(top) / common).resolve()), top)
        except (ValueError, OSError, subprocess.TimeoutExpired):
            continue
    for repo in set(repos.values()):
        try:
            base = conflicts.default_base(repo)
            trees = [(p, b) for p, b in conflicts.list_worktrees(repo) if b != base]
            sets = {p: conflicts.changes(p, base) for p, _ in trees}
        except (ValueError, OSError, subprocess.TimeoutExpired):
            continue
        for i, (pa, ba) in enumerate(trees):
            for pb, bb in trees[i + 1:]:
                overlaps, _ = conflicts.compare(sets[pa], sets[pb])
                if overlaps:
                    files = [p for p, _ in overlaps]
                    risks.setdefault(pa, []).append((bb, files))
                    risks.setdefault(pb, []).append((ba, files))
    return risks


def ago(when):
    from evidence_index import ago as fmt
    return fmt(when)


def pid_matches(pid, agent):
    """Is pid still this agent's own process? Guards against a reused process id."""
    from evidence_index import command_agent
    try:
        out = subprocess.run(['ps', '-o', 'command=', '-p', str(int(pid))], capture_output=True, text=True,
                             timeout=3).stdout
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return False
    return bool(out.strip()) and command_agent(out) == agent


def live_pid(row, matches=pid_matches):
    """The newest recorded process of this row's agent that is still running, else None."""
    for entry in row['entries']:
        pid = (entry.get('origin') or {}).get('agent_pid')
        if isinstance(pid, int) and pid > 1 and matches(pid, row['agent']):
            return pid
    return None


def stop_agent(pid, agent, force=False, matches=pid_matches, kill=os.kill, sleep=time.sleep):
    """Ask an agent to quit (SIGTERM), or force it (SIGKILL). 'refused' if pid is not that agent."""
    if not matches(pid, agent):
        return 'gone'
    try:
        kill(pid, signal.SIGKILL if force else signal.SIGTERM)
    except ProcessLookupError:
        return 'gone'
    except PermissionError:
        return 'refused'
    for _ in range(10):
        sleep(0.2)
        if not matches(pid, agent):
            return 'stopped'
    return 'still-running'


def items_for(row, expanded=None):
    """One line per saved answer, newest first; the open answer lists each of its citations."""
    items = []
    for entry in row['entries']:
        items.append(('entry', entry, None))
        if entry['id'] == expanded:
            items.extend(('cite', entry, c) for c in entry.get('citations') or [])
    return items


def entry_text(entry, row, expanded):
    cites = entry.get('citations') or []
    first = cites[0]['label'] if cites else entry.get('title', '')
    more = f'  (+{len(cites) - 1} more)' if len(cites) > 1 else ''
    mark = '●' if entry['id'] in row['unseen'] else ' '
    arrow = '▾' if entry['id'] == expanded else '▸' if len(cites) > 1 else ' '
    return f"{mark} {arrow} {first[:44]}{more}"


def render(rows, selected, focus, item_selected, risks, width, height, now_text='', expanded=None,
           live=None, notice=''):
    """Return [(text, style)] lines, padded to the screen. Styles: head, row, sel, new, warn, dim, plain."""
    live = live or {}
    lines = []
    total_new = sum(r['new'] for r in rows)
    lines.append((f"PageGuide dashboard  ·  {len(rows)} agent{'s' if len(rows) != 1 else ''}  ·  "
                  f"{total_new} new{('  ·  ' + now_text) if now_text else ''}", 'head'))
    lines.append(('', 'plain'))
    if not rows:
        lines.append(('No evidence yet. Agents that cite with the pg skill appear here.', 'dim'))
    list_height = max(3, min(len(rows), (height - 8) // 2 + 1))
    start = max(0, min(selected - list_height + 1, len(rows) - list_height)) if selected >= list_height else 0
    for i, row in enumerate(rows[start:start + list_height], start):
        risk = risks.get(row['worktree']) or []
        status = f"{row['new']} new" if row['new'] else 'seen'
        warn = f"  ⚠ overlaps {', '.join(sorted({b for b, _ in risk}))}" if risk else ''
        name = row_name(row)[:22] + (' ▶' if live.get(row['key']) else '')
        text = f"{'▸' if i == selected else ' '} {name:<24} {status:>6}  {ago(row['time']):>9}  {row_where(row)[:28]:<28}{warn}"
        style = 'sel' if i == selected and focus == 'rows' else 'warn' if risk else 'new' if row['new'] else 'row'
        lines.append((text[:width], style))
    if len(rows) > list_height:
        lines.append((f"  … {len(rows) - list_height} more rows (scroll with ↑↓)", 'dim'))
    lines.append(('', 'plain'))
    if rows:
        row = rows[min(selected, len(rows) - 1)]
        pid = live.get(row['key'])
        lines.append((f"Answers from {row_name(row)}  ({row_where(row)})"
                      + (f"  ·  running, pid {pid}" if pid else ''), 'head'))
        items = items_for(row, expanded)
        room = max(2, height - len(lines) - 6)
        first = max(0, min(item_selected - room + 1, len(items) - room)) if item_selected >= room else 0
        for j, (kind, entry, cite) in enumerate(items[first:first + room], first):
            chosen = j == item_selected and focus == 'cites'
            if kind == 'entry':
                text = f"{'▸' if chosen else ' '} {entry_text(entry, row, expanded)}"
                text = f"{text:<66}  {ago(entry['time']):>9}"
            else:
                text = f"{'▸' if chosen else ' '}       [{cite['number']}] {cite['label'][:46]}"
            lines.append((text[:width], 'sel' if chosen else 'row'))
        if len(items) > room:
            lines.append((f"  … {len(items) - room} more", 'dim'))
        for other, files in (risks.get(row['worktree']) or [])[:3]:
            lines.append((f"⚠ Same lines as {other}: {', '.join(files[:4])}", 'warn'))
    while len(lines) < height - 2:
        lines.append(('', 'plain'))
    lines = [(text[:width], style) for text, style in lines[:height - 2]]
    lines.append((notice[:width], 'warn' if notice else 'plain'))
    lines.append((KEYS[:width], 'dim'))
    return lines


PLAN_KEYS = '↑↓ task  Enter open evidence  d mark done  D unmark  x stop  r seen  p agents  q quit'


def task_order(plan, done, rows, live):
    import plan as planning
    return [tid for kind, _, tid in planning.plan_lines(plan, done, rows, live) if kind == 'task']


def plan_screen(state, rows, live, risks, selected, width, height, notice=''):
    """The plan view: attention list, then tasks grouped by wave with what each waits for."""
    import plan as planning
    plan, done = state['plan'], state['done']
    stat = planning.statuses(plan, done, rows, live)
    lines = [(f"PageGuide plan  ·  {plan['name']}  ·  {sum(1 for v in stat.values() if v == 'done')}/{len(stat)} done"
              f"  ·  {sum(1 for v in stat.values() if v == 'running')} running", 'head'), ('', 'plain')]
    notes = planning.attention(plan, done, rows, live, risks)
    if notes:
        lines.append(('Needs attention', 'head'))
        limit = max(1, min(5, (height - 8) // 3))  # leave the tasks room on a small screen
        for kind, text in notes[:limit]:
            lines.append((('⚠ ' if kind == 'warn' else '● ') + text, 'warn' if kind == 'warn' else 'new'))
        if len(notes) > limit:
            lines.append((f'  … {len(notes) - limit} more', 'dim'))
        lines.append(('', 'plain'))
    body = planning.plan_lines(plan, done, rows, live)
    room = max(3, height - len(lines) - 2)
    chosen = next((n for n, (k, _, t) in enumerate(body) if k == 'task' and t == selected), 0)
    first = min(chosen - room + 2, max(0, len(body) - room)) if chosen >= room - 1 else 0
    for kind, text, tid in body[first:first + room]:
        if kind == 'task':
            style = 'sel' if tid == selected else 'row'
            text = ('▸ ' if tid == selected else '  ') + text
        else:
            style = {'head': 'head', 'dep': 'dim'}.get(kind, 'row')
            text = text if kind == 'head' else text
        lines.append((text, style))
    while len(lines) < height - 2:
        lines.append(('', 'plain'))
    lines = [(t[:width], st) for t, st in lines[:height - 2]]
    lines.append((notice[:width], 'warn' if notice else 'plain'))
    lines.append((PLAN_KEYS[:width], 'dim'))
    return lines


ARROWS = {ord('A'): 'UP', ord('B'): 'DOWN', ord('C'): 'RIGHT', ord('D'): 'LEFT'}


def read_key(screen, curses, tick=1000):
    """Next key. A raw escape sequence is read whole, so an arrow that curses did not recognise
    (slow terminal, the other cursor-key mode) never looks like a lone Esc. Returns -1 for a
    refresh tick or an ignored sequence, and 27 only for a real Esc key press."""
    key = screen.getch()
    if key != 27:
        return key
    screen.nodelay(True)
    rest = []
    try:
        for _ in range(32):
            nxt = screen.getch()
            if nxt == -1:
                break
            rest.append(nxt)
            if len(rest) > 1 and nxt not in range(0x30, 0x40) and nxt != ord('['):
                break  # a sequence's final byte
    finally:
        screen.timeout(tick)
    if not rest:
        return 27
    if rest[0] in (ord('['), ord('O')) and rest[-1] in ARROWS:
        return getattr(curses, 'KEY_' + ARROWS[rest[-1]])
    return -1


def mark_row(row, seen, value):
    for e in row['entries']:
        (seen.add if value else seen.discard)(e['id'])


def open_citation(url, screen, curses):
    curses.def_prog_mode()
    curses.endwin()
    try:
        subprocess.run([sys.executable, str(SCRIPT), 'open', url])
    finally:
        curses.reset_prog_mode()
        screen.keypad(True)
        curses.flushinp()
        screen.clear()
        screen.refresh()


def run(args):
    import curses
    from evidence_index import entries

    def load():
        return build_rows(entries(args.agent, args.repo, args.branch, args.label), seen)

    def loop(screen):
        nonlocal seen
        curses.curs_set(0)
        curses.use_default_colors()
        styles = {'plain': 0, 'head': curses.A_BOLD, 'row': 0, 'dim': curses.A_DIM, 'sel': curses.A_REVERSE}
        if curses.has_colors():
            curses.start_color()
            curses.init_pair(1, curses.COLOR_GREEN, -1)
            curses.init_pair(2, curses.COLOR_YELLOW, -1)
            styles.update(new=curses.color_pair(1) | curses.A_BOLD, warn=curses.color_pair(2) | curses.A_BOLD)
        else:
            styles.update(new=curses.A_BOLD, warn=curses.A_BOLD)
        screen.timeout(1000)
        selected = item = 0
        focus, risks, risk_time, expanded = 'rows', {}, 0, None
        live, live_time, notice, confirm = {}, 0, '', None
        view, task_pick, plan_state = ('plan' if args.plan else 'agents'), None, None
        while True:
            seen = load_seen()
            rows = load()
            selected = max(0, min(selected, len(rows) - 1))
            if time.time() - risk_time > RISK_REFRESH and rows:
                risks, risk_time = conflict_risks({r['worktree'] for r in rows}), time.time()
            if time.time() - live_time > 3:
                live, live_time = {r['key']: live_pid(r) for r in rows}, time.time()
            import plan as planning
            plan_state, plan_problem = read_plan(args.plan)
            if view == 'plan' and not plan_state:
                view, notice = 'agents', plan_problem
            order = task_order(plan_state['plan'], plan_state['done'], rows, live) if plan_state else []
            task_pick = task_pick if task_pick in order else (order[0] if order else None)
            row = rows[selected] if rows else None
            items = items_for(row, expanded) if row else []
            item = max(0, min(item, len(items) - 1)) if items else 0
            h, w = screen.getmaxyx()
            screen.erase()
            shown = confirm['prompt'] if confirm else notice
            frame = (plan_screen(plan_state, rows, live, risks, task_pick, w - 1, h, shown) if view == 'plan'
                     else render(rows, selected, focus, item, risks, w - 1, h, expanded=expanded, live=live, notice=shown))
            for y, (text, style) in enumerate(frame):
                try:
                    screen.addstr(y, 0, text, styles.get(style, 0))
                except curses.error:
                    pass
            screen.refresh()
            key = read_key(screen, curses)
            if confirm:  # a pending stop: only y proceeds, any key cancels (the refresh tick does not)
                if key == -1:
                    continue
                action, notice = confirm, ''
                confirm = None
                if key in (ord('y'), ord('Y')):
                    result = stop_agent(action['pid'], action['agent'], force=action['force'])
                    notice = {'stopped': f"Stopped {action['name']}.", 'gone': f"{action['name']} had already exited.",
                              'refused': 'Not allowed to stop that process.',
                              'still-running': f"{action['name']} is still running. Press X to force-kill it."}[result]
                    live_time = 0
                else:
                    notice = 'Cancelled.'
                continue
            if key == -1:  # a refresh tick: keep any notice on screen until a real key
                continue
            notice = ''
            if key == ord('q'):
                return
            if key == ord('p') or (key == 27 and view == 'plan'):
                if view == 'plan':
                    view = 'agents'
                elif plan_state:
                    view = 'plan'
                else:
                    notice = plan_problem
                continue
            if view == 'plan':
                mine = planning.rows_by_task(plan_state['plan'], rows).get(task_pick, [])
                if key in (curses.KEY_DOWN, ord('j')) and order:
                    task_pick = order[min(order.index(task_pick) + 1, len(order) - 1)]
                elif key in (curses.KEY_UP, ord('k')) and order:
                    task_pick = order[max(order.index(task_pick) - 1, 0)]
                elif key in (ord('d'), ord('D')) and task_pick:
                    set_confirmed(plan_state['path'], task_pick, key == ord('d'))
                elif key in (10, 13, curses.KEY_ENTER):
                    target = next(((e, r) for r in mine for e in r['entries'] if e['id'] in r['unseen']), None) \
                        or next(((r['entries'][0], r) for r in mine if r['entries']), None)
                    cite = ((target[0].get('citations') or [None])[0]) if target else None
                    if cite:
                        seen.add(target[0]['id'])
                        save_seen(seen)
                        open_citation(cite['url'], screen, curses)
                    else:
                        notice = f'{task_pick} has no evidence yet. Start its agent with PAGEGUIDE_LABEL={task_pick}.'
                elif key in (ord('r'), ord('u')):
                    for r in mine:
                        mark_row(r, seen, key == ord('r'))
                    save_seen(seen)
                elif key in (ord('x'), ord('X')):
                    runner = next((r for r in mine if live.get(r['key'])), None)
                    if not runner:
                        notice = f'{task_pick} is not running, or its evidence has no recorded process.'
                    else:
                        pid = live[runner['key']]
                        name = f"{row_name(runner)} (pid {pid})"
                        confirm = dict(pid=pid, agent=runner['agent'], name=name, key=runner['key'], force=key == ord('X'),
                                       prompt=f"{'Force-kill' if key == ord('X') else 'Stop'} {name}? Press y to confirm, any other key cancels.")
                continue
            if not row:
                continue
            if key in (curses.KEY_DOWN, ord('j')):
                if focus == 'rows':
                    selected, item, expanded = min(selected + 1, len(rows) - 1), 0, None
                else:
                    item = min(item + 1, len(items) - 1)
            elif key in (curses.KEY_UP, ord('k')):
                if focus == 'rows':
                    selected, item, expanded = max(selected - 1, 0), 0, None
                else:
                    item = max(item - 1, 0)
            elif key in (curses.KEY_RIGHT, ord('l'), 9):
                if focus == 'rows':
                    focus = 'cites' if items else 'rows'
                elif items and items[item][0] == 'entry' and len(items[item][1].get('citations') or []) > 1:
                    expanded = None if expanded == items[item][1]['id'] else items[item][1]['id']
            elif key in (curses.KEY_LEFT, ord('h')):
                if focus == 'cites' and expanded:
                    item = next((n for n, it in enumerate(items) if it[0] == 'entry' and it[1]['id'] == expanded), 0)
                    expanded = None
                else:
                    focus = 'rows'
            elif key in (10, 13, curses.KEY_ENTER) and items:
                if focus == 'rows':  # newest answer you have not opened, else the newest
                    target = next((e for e in row['entries'] if e['id'] not in seen), row['entries'][0])
                    cite = (target.get('citations') or [None])[0]
                else:
                    _, target, cite = items[item]
                    cite = cite or (target.get('citations') or [None])[0]
                if cite:
                    seen.add(target['id'])
                    save_seen(seen)
                    open_citation(cite['url'], screen, curses)
            elif key == ord('r'):
                mark_row(row, seen, True)
                save_seen(seen)
            elif key == ord('u'):
                mark_row(row, seen, False)
                save_seen(seen)
            elif key == ord('c'):
                risk_time = 0
            elif key in (ord('d'), ord('D')):
                notice = 'd marks a task done in the plan view: press p first.'
            elif key in (ord('x'), ord('X')):
                pid = live.get(row['key']) or live_pid(row)
                if not pid:
                    notice = ("Can't stop this one: it isn't running, or its evidence was made before "
                              "PageGuide recorded the agent's process.")
                else:
                    name = f"{row_name(row)} (pid {pid})"
                    confirm = dict(pid=pid, agent=row['agent'], name=name, key=row['key'], force=key == ord('X'),
                                   prompt=f"{'Force-kill' if key == ord('X') else 'Stop'} {name}? Press y to confirm, any other key cancels.")

    seen = load_seen()
    curses.wrapper(loop)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog='pageguide.py dashboard',
                                     description='Full-screen view of every agent and its evidence')
    parser.add_argument('--agent')
    parser.add_argument('--repo')
    parser.add_argument('--branch')
    parser.add_argument('--label')
    parser.add_argument('--plan', metavar='FILE', help='Plan file to show (also: $PAGEGUIDE_PLAN, or pageguide-plan.json in this repo); press p in the dashboard')
    parser.add_argument('--once', action='store_true', help='Print one frame as text and exit')
    args = parser.parse_args(argv)
    if args.once or not (sys.stdin.isatty() and sys.stdout.isatty()):
        from evidence_index import entries
        seen = load_seen()
        rows = build_rows(entries(args.agent, args.repo, args.branch, args.label), seen)
        risks = conflict_risks({r['worktree'] for r in rows}) if rows else {}
        live = {r['key']: live_pid(r) for r in rows}
        width = os.get_terminal_size().columns if sys.stdout.isatty() else 100
        if args.plan:
            import plan as planning
            state, problem = read_plan(args.plan)
            if not state:
                print('pageguide: ' + problem, file=sys.stderr)
                return 2
            order = task_order(state['plan'], state['done'], rows, live)
            for text, _ in plan_screen(state, rows, live, risks, order[0] if order else None, width, 30):
                if text:
                    print(text)
            return 0
        for text, _ in render(rows, 0, 'rows', 0, risks, width, 24, live=live):
            if text:
                print(text)
        return 0
    return run(args)
